# Whisper Service

Keep Whisper model loaded in RAM for fast, repeated transcriptions.

## Features

- 🚀 **Model stays loaded** - No reload delay between transcriptions
- 🎯 **REST API** - Submit jobs, check progress, get results
- 🌐 **Web UI** - Easy model selection and job management
- ⚙️ **Background processing** - Non-blocking job queue
- 📊 **Real-time progress** - Granular updates every 2 seconds (30% → 90%)
- ⏱️  **Duration tracking** - See total encoding time for each job
- 🛑 **Job cancellation** - Cancel running or queued jobs
- 📋 **Verbose logging** - Detailed logs with debugging info
- 🔄 **Multiple models** - Switch between tiny, base, small, medium, large, large-v3-turbo
- 🔧 **Auto-start** - launchd integration for automatic startup (macOS)

## Quick Start

### 1. Install dependencies

```bash
cd ~/code/whisper-service

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install requirements
pip install -r requirements.txt
```

### 2. Start the service

```bash
python main.py
```

The service will:
- Load the default model (`large-v3-turbo`) into RAM
- Start the API server on `http://localhost:8765`
- Open the web UI at `http://localhost:8765`

### 3. Use the Web UI

1. **Select a model** - Click on a model to load it into RAM
2. **Submit a job** - Enter file path and optional language
3. **Watch progress** - Jobs update in real-time
4. **Get results** - Transcription appears when complete

## API Endpoints

### Models

**GET** `/api/models`  
List available models and current loaded model

**POST** `/api/models/{model_name}/load`  
Load a specific model into RAM

### Transcription

**POST** `/api/transcribe`  
Submit a transcription job

```json
{
  "file_path": "/path/to/audio.mp3",
  "language": "en",  // optional
  "task": "transcribe"  // or "translate"
}
```

Response:
```json
{
  "job_id": "uuid-here"
}
```

**GET** `/api/jobs/{job_id}`  
Get job status and result

**GET** `/api/jobs`  
List all jobs

**DELETE** `/api/jobs/{job_id}`  
Delete a completed/failed job

### Health

**GET** `/health`  
Health check endpoint

## Usage Examples

### cURL

```bash
# Submit job
curl -X POST http://localhost:8765/api/transcribe \
  -H "Content-Type: application/json" \
  -d '{"file_path": "/tmp/audio.mp3", "language": "en"}'

# Check status
curl http://localhost:8765/api/jobs/{job_id}

# List all jobs
curl http://localhost:8765/api/jobs

# Load different model
curl -X POST http://localhost:8765/api/models/medium/load
```

### Python

```python
import requests

# Submit job
resp = requests.post("http://localhost:8765/api/transcribe", json={
    "file_path": "/tmp/audio.mp3",
    "language": "de"
})
job_id = resp.json()["job_id"]

# Poll for result
import time
while True:
    resp = requests.get(f"http://localhost:8765/api/jobs/{job_id}")
    job = resp.json()
    
    if job["status"] == "completed":
        print("Transcript:", job["result"])
        break
    elif job["status"] == "failed":
        print("Error:", job["error"])
        break
    
    print(f"Progress: {job['progress'] * 100:.0f}%")
    time.sleep(2)
```

## Configuration

Edit `main.py` to change:

```python
DEFAULT_MODEL = "large-v3-turbo"  # Model to load on startup
DEVICE = "cpu"  # Change to "cuda" for GPU
PORT = 8765  # API server port
```

## Models

| Model | Size | Speed | Quality |
|-------|------|-------|---------|
| `tiny` | 72 MB | Fastest | Low |
| `base` | 142 MB | Fast | Medium |
| `small` | 461 MB | Good | Good |
| `medium` | 1.4 GB | Slow | High |
| `large` | 2.9 GB | Slowest | Highest |
| `large-v3-turbo` | 1.5 GB | Medium | High |

**Recommendation:** Use `large-v3-turbo` for best quality/speed tradeoff.

## Performance

**Model loading time:**
- `small`: ~2-3 seconds
- `medium`: ~5-8 seconds
- `large-v3-turbo`: ~8-12 seconds

**Transcription speed (CPU):**
- Roughly 1x realtime (1 min audio = 1 min processing)
- Varies by CPU, model size, and audio complexity

**RAM usage:**
- `small`: ~2-3 GB
- `medium`: ~4-6 GB
- `large-v3-turbo`: ~6-8 GB

## Troubleshooting

**Model fails to load:**
- Check if model is downloaded (first run auto-downloads)
- Ensure enough RAM available
- Check `~/.cache/whisper/` for model files

**Transcription fails:**
- Verify file path is absolute
- Check file format (MP3, WAV, M4A, OGG supported)
- Ensure file is readable

**Service crashes:**
- Check RAM usage - large models need 6-8 GB
- Try smaller model first
- Check logs for errors

## Development

**Run in development mode:**
```bash
uvicorn main:app --reload --port 8765
```

**Run tests:**
```bash
pytest tests/
```

## License

MIT

## Author

Built with ❤️ for Yannick by Alphons
