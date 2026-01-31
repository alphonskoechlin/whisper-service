#!/usr/bin/env python3
"""
Whisper Service - Keep model loaded in RAM, provide REST API for transcription
Uses system-installed Whisper (via brew) instead of Python package
"""

import os
import uuid
import time
import threading
import queue
import subprocess
import json
from pathlib import Path
from typing import Optional, Dict, List
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel


# ============================================================================
# Configuration
# ============================================================================

WHISPER_BIN = "/usr/local/bin/whisper"
MODELS_DIR = Path.home() / ".cache" / "whisper"
MODELS_AVAILABLE = ["tiny", "base", "small", "medium", "large", "large-v3-turbo"]
DEFAULT_MODEL = "large-v3-turbo"


# ============================================================================
# Data Models
# ============================================================================

class TranscriptionRequest(BaseModel):
    file_path: str
    language: Optional[str] = None
    task: str = "transcribe"  # or "translate"


class TranscriptionJob(BaseModel):
    job_id: str
    file_path: str
    language: Optional[str]
    task: str
    status: str  # queued, processing, completed, failed, cancelled
    progress: float = 0.0
    result: Optional[str] = None
    error: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    last_update: Optional[datetime] = None
    process_pid: Optional[int] = None


class ModelInfo(BaseModel):
    name: str
    loaded: bool
    size_mb: Optional[float] = None


# ============================================================================
# Global State
# ============================================================================

class WhisperService:
    def __init__(self):
        self.model_name = None
        
        # Job management
        self.jobs: Dict[str, TranscriptionJob] = {}
        self.job_queue = queue.Queue()
        self.worker_thread = None
        self.running = False
        
    def load_model(self, model_name: str):
        """'Load' a Whisper model (just sets the default)"""
        print(f"Setting default model to '{model_name}'...")
        
        if model_name not in MODELS_AVAILABLE:
            print(f"❌ Unknown model: {model_name}")
            return False
        
        # Check if model file exists
        model_file = MODELS_DIR / f"{model_name}.pt"
        if not model_file.exists():
            print(f"⚠️  Model file not found: {model_file}")
            print(f"   Will be downloaded on first use")
        
        self.model_name = model_name
        print(f"✅ Default model set to '{model_name}'")
        
        return True
    
    def get_model_info(self) -> List[ModelInfo]:
        """Get info about available models"""
        models = []
        for name in MODELS_AVAILABLE:
            model_file = MODELS_DIR / f"{name}.pt"
            
            info = ModelInfo(
                name=name,
                loaded=(self.model_name == name),
                size_mb=model_file.stat().st_size / 1024 / 1024 if model_file.exists() else None
            )
            models.append(info)
        
        return models
    
    def submit_job(self, file_path: str, language: Optional[str], task: str) -> str:
        """Submit a transcription job to the queue"""
        job_id = str(uuid.uuid4())
        
        job = TranscriptionJob(
            job_id=job_id,
            file_path=file_path,
            language=language,
            task=task,
            status="queued",
            created_at=datetime.now()
        )
        
        self.jobs[job_id] = job
        self.job_queue.put(job_id)
        
        print(f"📝 Job {job_id} queued: {file_path}")
        return job_id
    
    def process_jobs(self):
        """Worker thread to process jobs from the queue"""
        print("🔧 Worker thread started")
        
        last_stuck_check = time.time()
        
        while self.running:
            # Check for stuck jobs every 30 seconds
            if time.time() - last_stuck_check > 30:
                self.check_stuck_jobs()
                last_stuck_check = time.time()
            
            try:
                # Wait for a job (with timeout so we can check self.running)
                job_id = self.job_queue.get(timeout=1.0)
            except queue.Empty:
                continue
            
            job = self.jobs[job_id]
            
            try:
                # Update status
                job.status = "processing"
                job.started_at = datetime.now()
                job.last_update = datetime.now()
                job.progress = 0.1
                
                print(f"🎤 Processing job {job_id}: {job.file_path}")
                
                # Check if file exists
                if not Path(job.file_path).exists():
                    raise Exception(f"File not found: {job.file_path}")
                
                # Build whisper command
                cmd = [
                    WHISPER_BIN,
                    job.file_path,
                    "--model", self.model_name or DEFAULT_MODEL,
                    "--output_format", "txt",
                    "--output_dir", "/tmp",
                ]
                
                if job.language:
                    cmd.extend(["--language", job.language])
                
                if job.task == "translate":
                    cmd.extend(["--task", "translate"])
                
                job.progress = 0.3
                job.last_update = datetime.now()
                
                # Run whisper (Popen for PID tracking)
                print(f"Running: {' '.join(cmd)}")
                process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True
                )
                
                job.process_pid = process.pid
                job.progress = 0.5
                job.last_update = datetime.now()
                
                # Wait for completion
                stdout, stderr = process.communicate(timeout=1800)  # 30 minute timeout
                
                job.progress = 0.9
                job.last_update = datetime.now()
                
                if process.returncode != 0:
                    raise Exception(f"Whisper failed: {stderr}")
                
                # Read output file
                input_file = Path(job.file_path)
                output_file = Path("/tmp") / f"{input_file.stem}.txt"
                
                if not output_file.exists():
                    raise Exception(f"Output file not found: {output_file}")
                
                job.result = output_file.read_text()
                job.status = "completed"
                job.progress = 1.0
                job.completed_at = datetime.now()
                
                # Clean up output file
                output_file.unlink()
                
                elapsed = (job.completed_at - job.started_at).total_seconds()
                print(f"✅ Job {job_id} completed in {elapsed:.2f}s")
                
            except subprocess.TimeoutExpired:
                job.status = "failed"
                job.error = "Transcription timeout (30 minutes exceeded)"
                job.completed_at = datetime.now()
                
                # Kill the process
                if job.process_pid:
                    try:
                        import os
                        import signal
                        os.kill(job.process_pid, signal.SIGKILL)
                    except:
                        pass
                
                print(f"❌ Job {job_id} timed out")
            
            except Exception as e:
                # Check if job was cancelled
                if job.status == "cancelled":
                    print(f"🛑 Job {job_id} was cancelled")
                else:
                    job.status = "failed"
                    job.error = str(e)
                    job.completed_at = datetime.now()
                    print(f"❌ Job {job_id} failed: {e}")
            
            finally:
                self.job_queue.task_done()
    
    def start_worker(self):
        """Start the background worker thread"""
        if self.worker_thread is None or not self.worker_thread.is_alive():
            self.running = True
            self.worker_thread = threading.Thread(target=self.process_jobs, daemon=True)
            self.worker_thread.start()
    
    def stop_worker(self):
        """Stop the background worker thread"""
        self.running = False
        if self.worker_thread:
            self.worker_thread.join(timeout=5.0)
    
    def cancel_job(self, job_id: str) -> bool:
        """Cancel a running job"""
        if job_id not in self.jobs:
            return False
        
        job = self.jobs[job_id]
        
        if job.status not in ["queued", "processing"]:
            return False
        
        # Kill the process if running
        if job.process_pid:
            try:
                import os
                import signal
                os.kill(job.process_pid, signal.SIGTERM)
                print(f"🛑 Killed process {job.process_pid} for job {job_id}")
            except Exception as e:
                print(f"⚠️  Failed to kill process: {e}")
        
        job.status = "cancelled"
        job.completed_at = datetime.now()
        job.error = "Job cancelled by user"
        
        return True
    
    def check_stuck_jobs(self):
        """Check for stuck jobs and mark them as failed"""
        now = datetime.now()
        
        for job in self.jobs.values():
            if job.status == "processing":
                # Check if last update was more than 5 minutes ago
                if job.last_update:
                    elapsed = (now - job.last_update).total_seconds()
                    if elapsed > 300:  # 5 minutes
                        print(f"⚠️  Job {job.job_id} appears stuck (no update for {elapsed:.0f}s)")
                        job.status = "failed"
                        job.error = f"Job stuck - no progress for {elapsed:.0f} seconds"
                        job.completed_at = now
                        
                        # Try to kill the process
                        if job.process_pid:
                            try:
                                import os
                                import signal
                                os.kill(job.process_pid, signal.SIGKILL)
                                print(f"🛑 Force-killed stuck process {job.process_pid}")
                            except:
                                pass


# ============================================================================
# FastAPI App
# ============================================================================

app = FastAPI(title="Whisper Service", version="1.0.0")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

# Global service instance
service = WhisperService()


@app.on_event("startup")
async def startup():
    """Load default model on startup"""
    print("🚀 Starting Whisper Service...")
    service.load_model(DEFAULT_MODEL)
    service.start_worker()


@app.on_event("shutdown")
async def shutdown():
    """Clean up on shutdown"""
    print("🛑 Shutting down Whisper Service...")
    service.stop_worker()


# ============================================================================
# Web UI
# ============================================================================

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """Serve the web UI"""
    return templates.TemplateResponse("index.html", {"request": request})


# ============================================================================
# API Endpoints
# ============================================================================

@app.get("/api/models")
async def get_models():
    """Get list of available models"""
    return {
        "models": service.get_model_info(),
        "current": service.model_name
    }


@app.post("/api/models/{model_name}/load")
async def load_model(model_name: str):
    """Load a specific model"""
    if model_name not in MODELS_AVAILABLE:
        raise HTTPException(status_code=400, detail=f"Unknown model: {model_name}")
    
    success = service.load_model(model_name)
    
    if not success:
        raise HTTPException(status_code=500, detail="Failed to load model")
    
    return {"success": True, "model": model_name}


@app.post("/api/transcribe")
async def transcribe(request: TranscriptionRequest):
    """Submit a transcription job"""
    # Validate file exists
    if not Path(request.file_path).exists():
        raise HTTPException(status_code=404, detail=f"File not found: {request.file_path}")
    
    # Submit job
    job_id = service.submit_job(
        file_path=request.file_path,
        language=request.language,
        task=request.task
    )
    
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str):
    """Get job status and result"""
    if job_id not in service.jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    
    return service.jobs[job_id]


@app.get("/api/jobs")
async def list_jobs():
    """List all jobs"""
    return {
        "jobs": list(service.jobs.values()),
        "total": len(service.jobs)
    }


@app.post("/api/jobs/{job_id}/cancel")
async def cancel_job(job_id: str):
    """Cancel a running or queued job"""
    if job_id not in service.jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    
    success = service.cancel_job(job_id)
    
    if not success:
        raise HTTPException(status_code=400, detail="Job cannot be cancelled (already completed/failed)")
    
    return {"success": True, "job_id": job_id}


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str):
    """Delete a job"""
    if job_id not in service.jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    
    job = service.jobs[job_id]
    
    if job.status == "processing":
        # Cancel instead of just deleting
        service.cancel_job(job_id)
    
    del service.jobs[job_id]
    return {"success": True}


@app.get("/health")
async def health():
    """Health check endpoint"""
    return {
        "status": "ok",
        "model_loaded": service.model_name is not None,
        "model_name": service.model_name,
        "jobs_total": len(service.jobs),
        "jobs_queued": service.job_queue.qsize()
    }


if __name__ == "__main__":
    import uvicorn
    
    print("=" * 80)
    print("Whisper Service - Using system Whisper CLI")
    print("=" * 80)
    
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8765,
        log_level="info"
    )
