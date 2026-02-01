#!/usr/bin/env python3
"""
Whisper Service - Keep model loaded in RAM, provide REST API for transcription
Uses system-installed Whisper (via brew) instead of Python package
"""

import os
import sys
import uuid
import time
import threading
import queue
import subprocess
import json
import logging
from pathlib import Path
from typing import Optional, Dict, List
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
import re

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler('/tmp/whisper-service-detailed.log')
    ]
)
logger = logging.getLogger(__name__)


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


class YouTubeRequest(BaseModel):
    url: str  # YouTube URL or video ID
    audio_only: bool = True  # Download audio only (faster) or full video
    language: Optional[str] = None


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
    duration_seconds: Optional[float] = None  # Total encoding time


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
        logger.info(f"Setting default model to '{model_name}'...")
        
        if model_name not in MODELS_AVAILABLE:
            logger.info(f"❌ Unknown model: {model_name}")
            return False
        
        # Check if model file exists
        model_file = MODELS_DIR / f"{model_name}.pt"
        if not model_file.exists():
            logger.info(f"⚠️  Model file not found: {model_file}")
            logger.info(f"   Will be downloaded on first use")
        
        self.model_name = model_name
        logger.info(f"✅ Default model set to '{model_name}'")
        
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
        
        logger.info(f"📝 Job {job_id} queued")
        logger.info(f"   File: {file_path}")
        logger.info(f"   Language: {language or 'auto-detect'}")
        logger.info(f"   Task: {task}")
        logger.info(f"   Queue size: {self.job_queue.qsize()}")
        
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
                
                logger.info("=" * 80)
                logger.info(f"🎤 Starting job {job_id}")
                logger.info(f"   File: {job.file_path}")
                logger.info(f"   Size: {Path(job.file_path).stat().st_size / 1024 / 1024:.2f} MB")
                logger.info(f"   Model: {self.model_name or DEFAULT_MODEL}")
                logger.info("=" * 80)
                
                # Check if file exists
                if not Path(job.file_path).exists():
                    raise Exception(f"File not found: {job.file_path}")
                
                # Build whisper command with verbose output
                cmd = [
                    WHISPER_BIN,
                    job.file_path,
                    "--model", self.model_name or DEFAULT_MODEL,
                    "--output_format", "txt",
                    "--output_dir", "/tmp",
                    "--verbose", "True",  # Enable verbose output
                ]
                
                if job.language:
                    cmd.extend(["--language", job.language])
                
                if job.task == "translate":
                    cmd.extend(["--task", "translate"])
                
                job.progress = 0.3
                job.last_update = datetime.now()
                
                # Run whisper (Popen for real-time output and PID tracking)
                logger.info(f"🎬 Running: {' '.join(cmd)}")
                
                # Use unbuffered output by setting PYTHONUNBUFFERED
                env = os.environ.copy()
                env['PYTHONUNBUFFERED'] = '1'
                
                process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,  # Combine stderr into stdout
                    text=True,
                    bufsize=0,  # Unbuffered
                    env=env
                )
                
                job.process_pid = process.pid
                logger.info(f"📍 Process PID: {process.pid}")
                
                # Read output with a thread to avoid blocking
                output_lines = []
                last_progress_update = time.time()
                last_line_time = time.time()
                
                def read_output():
                    """Thread to read output non-blocking"""
                    for line in iter(process.stdout.readline, ''):
                        if not line:
                            break
                        line = line.strip()
                        if line:
                            logger.info(f"  [Whisper] {line}")
                            output_lines.append(line)
                
                reader_thread = threading.Thread(target=read_output, daemon=True)
                reader_thread.start()
                
                # Monitor progress while process is running
                while process.poll() is None:
                    current_time = time.time()
                    
                    # Update progress every 2 seconds (gradual increment)
                    if current_time - last_progress_update > 2:
                        if job.progress < 0.9:
                            job.progress = min(0.9, job.progress + 0.02)
                            job.last_update = datetime.now()
                            last_progress_update = current_time
                            logger.info(f"   Progress: {job.progress * 100:.0f}%")
                    
                    time.sleep(1)
                
                # Wait for reader thread to finish
                reader_thread.join(timeout=5)
                
                job.progress = 0.95
                job.last_update = datetime.now()
                
                if process.returncode != 0:
                    error_output = "\n".join(output_lines[-20:])  # Last 20 lines
                    logger.info(f"❌ Whisper failed with code {process.returncode}")
                    logger.info(f"   Last output:\n{error_output}")
                    raise Exception(f"Whisper failed (exit {process.returncode}): {error_output}")
                
                # Read output file
                input_file = Path(job.file_path)
                output_file = Path("/tmp") / f"{input_file.stem}.txt"
                
                logger.info(f"📂 Looking for output file: {output_file}")
                
                if not output_file.exists():
                    logger.error(f"❌ Output file not found: {output_file}")
                    logger.error(f"   Directory contents: {list(Path('/tmp').glob(f'{input_file.stem}*'))}")
                    raise Exception(f"Output file not found: {output_file}")
                
                job.result = output_file.read_text()
                job.status = "completed"
                job.progress = 1.0
                job.completed_at = datetime.now()
                job.duration_seconds = (job.completed_at - job.started_at).total_seconds()
                
                # Clean up output file
                output_file.unlink()
                
                result_length = len(job.result)
                
                logger.info("=" * 80)
                logger.info(f"✅ Job {job_id} COMPLETED")
                logger.info(f"   Duration: {job.duration_seconds:.2f}s")
                logger.info(f"   Transcript length: {result_length} characters")
                logger.info(f"   First 100 chars: {job.result[:100]}...")
                logger.info("=" * 80)
                
            except subprocess.TimeoutExpired:
                job.status = "failed"
                job.error = "Transcription timeout (30 minutes exceeded)"
                job.completed_at = datetime.now()
                job.duration_seconds = (job.completed_at - job.started_at).total_seconds()
                
                # Kill the process
                if job.process_pid:
                    try:
                        import signal
                        os.kill(job.process_pid, signal.SIGKILL)
                    except:
                        pass
                
                logger.info(f"❌ Job {job_id} timed out after {job.duration_seconds:.2f}s")
            
            except Exception as e:
                # Check if job was cancelled
                if job.status == "cancelled":
                    logger.info(f"🛑 Job {job_id} was cancelled")
                else:
                    job.status = "failed"
                    job.error = str(e)
                    job.completed_at = datetime.now()
                    if job.started_at:
                        job.duration_seconds = (job.completed_at - job.started_at).total_seconds()
                    logger.info(f"❌ Job {job_id} failed after {job.duration_seconds or 0:.2f}s: {e}")
            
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
                import signal
                os.kill(job.process_pid, signal.SIGTERM)
                logger.info(f"🛑 Killed process {job.process_pid} for job {job_id}")
            except Exception as e:
                logger.info(f"⚠️  Failed to kill process: {e}")
        
        job.status = "cancelled"
        job.completed_at = datetime.now()
        job.error = "Job cancelled by user"
        
        # Calculate duration
        if job.started_at:
            job.duration_seconds = (job.completed_at - job.started_at).total_seconds()
        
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
                        logger.info(f"⚠️  Job {job.job_id} appears stuck (no update for {elapsed:.0f}s)")
                        job.status = "failed"
                        job.error = f"Job stuck - no progress for {elapsed:.0f} seconds"
                        job.completed_at = now
                        
                        # Try to kill the process
                        if job.process_pid:
                            try:
                                import signal
                                os.kill(job.process_pid, signal.SIGKILL)
                                logger.info(f"🛑 Force-killed stuck process {job.process_pid}")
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


@app.post("/api/youtube/download")
async def download_youtube(request: YouTubeRequest):
    """Download audio from YouTube video and submit for transcription"""
    url_or_id = request.url
    
    try:
        # Normalize YouTube URL/ID - accept both full URLs and plain 11-char IDs
        video_id = None
        
        # Try extracting from URL first
        if url_or_id.startswith("http"):
            match = re.search(r"(?:youtube\.com\/watch\?v=|youtu\.be\/|youtube\.com\/embed\/)([a-zA-Z0-9_-]{11})", url_or_id)
            if match:
                video_id = match.group(1)
                logger.info(f"✅ Extracted video ID from URL: {video_id}")
        
        # If no URL match, try as plain ID
        if not video_id:
            if re.match(r"^[a-zA-Z0-9_-]{11}$", url_or_id):
                video_id = url_or_id
                logger.info(f"✅ Using plain video ID: {video_id}")
        
        # If still no match, error
        if not video_id:
            logger.error(f"Invalid YouTube URL or video ID: {url_or_id}")
            raise HTTPException(status_code=400, detail="Invalid YouTube URL or video ID (must be 11 alphanumeric characters for plain ID, or full URL)")
        
        url = f"https://www.youtube.com/watch?v={video_id}"
        
        # Create temp directory for downloads
        temp_dir = Path("/tmp/whisper-youtube")
        temp_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"📁 Temp directory: {temp_dir}")
        
        # Verify directory is writable
        if not os.access(temp_dir, os.W_OK):
            logger.error(f"Temp directory not writable: {temp_dir}")
            raise HTTPException(status_code=500, detail=f"Temp directory not writable: {temp_dir}")
        
        # Download using yt-dlp
        if request.audio_only:
            # Use template with explicit extension to avoid yt-dlp's automatic naming
            output_template = str(temp_dir / f"{video_id}.%(ext)s")
            expected_output = temp_dir / f"{video_id}.mp3"
            
            cmd = [
                "yt-dlp",
                "-x",                                    # Extract audio
                "--audio-format", "mp3",                # Convert to MP3
                "--audio-quality", "0",                 # Best quality
                "--remote-components", "ejs:github",    # Help solve JS challenges
                "-o", output_template,                  # Output template
                url
            ]
            logger.info(f"📥 Downloading AUDIO from YouTube (MP3): {url}")
        else:
            output_template = str(temp_dir / f"{video_id}.%(ext)s")
            expected_output = temp_dir / f"{video_id}.mp4"
            
            cmd = [
                "yt-dlp",
                "-f", "best",                           # Best video format
                "--remote-components", "ejs:github",    # Help solve JS challenges
                "-o", output_template,                  # Output template
                url
            ]
            logger.info(f"📥 Downloading VIDEO from YouTube (MP4): {url}")
        
        logger.info(f"🎬 yt-dlp command: {' '.join(cmd)}")
        
        # Run yt-dlp with better error handling
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        
        if result.returncode != 0:
            error_msg = result.stderr or result.stdout
            logger.error(f"❌ yt-dlp failed with code {result.returncode}")
            logger.error(f"   Output: {error_msg[-500:]}")  # Last 500 chars
            raise HTTPException(
                status_code=500,
                detail=f"Download failed (code {result.returncode}): {error_msg[-200:]}"
            )
        
        logger.info(f"🎬 yt-dlp output:\n{result.stdout[-500:]}")  # Last 500 chars of output
        
        # Find the actual downloaded file (yt-dlp may use different extension)
        # Try the expected path first
        output_path = None
        
        if expected_output.exists():
            output_path = expected_output
            logger.info(f"✅ Found expected file: {output_path}")
        else:
            # Search for any file matching the video ID in the temp directory
            matching_files = list(temp_dir.glob(f"{video_id}*"))
            if matching_files:
                output_path = matching_files[0]
                logger.info(f"✅ Found downloaded file: {output_path}")
            else:
                logger.error(f"❌ Downloaded file not found")
                logger.error(f"   Expected: {expected_output}")
                logger.error(f"   Directory contents: {list(temp_dir.glob('*'))}")
                raise HTTPException(status_code=500, detail="Download succeeded but output file not found")
        
        # Verify file is readable
        if not os.access(output_path, os.R_OK):
            logger.error(f"❌ Downloaded file not readable: {output_path}")
            raise HTTPException(status_code=500, detail=f"Downloaded file not readable: {output_path}")
        
        file_size_mb = output_path.stat().st_size / 1024 / 1024
        logger.info(f"✅ Downloaded successfully: {output_path} ({file_size_mb:.2f} MB)")
        
        # Submit for transcription
        job_id = service.submit_job(
            file_path=str(output_path),
            language=request.language,
            task="transcribe"
        )
        
        logger.info(f"📋 Submitted transcription job: {job_id}")
        
        return {
            "job_id": job_id,
            "video_id": video_id,
            "downloaded_file": str(output_path),
            "file_size_mb": file_size_mb,
            "audio_only": request.audio_only
        }
    
    except subprocess.TimeoutExpired:
        logger.error(f"❌ Download timeout (exceeded 10 minutes)")
        raise HTTPException(status_code=500, detail="Download timeout (exceeded 10 minutes)")
    except subprocess.CalledProcessError as e:
        logger.error(f"❌ yt-dlp subprocess error: {e}")
        logger.error(f"   stderr: {e.stderr}")
        logger.error(f"   stdout: {e.stdout}")
        raise HTTPException(status_code=500, detail=f"Download failed: {str(e)}")
    except FileNotFoundError:
        logger.error(f"❌ yt-dlp not found in PATH")
        raise HTTPException(status_code=500, detail="yt-dlp not installed. Install with: brew install yt-dlp")
    except HTTPException:
        # Re-raise HTTP exceptions
        raise
    except Exception as e:
        logger.error(f"❌ Unexpected error downloading YouTube video: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Unexpected error: {str(e)}")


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
