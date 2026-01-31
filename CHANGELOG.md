# Changelog

## v1.2.0 - 2026-01-31

### ✨ New Features

- **Duration Tracking:** Total encoding time now shown for all completed/failed/cancelled jobs
- **Verbose Logging:** Comprehensive logging with progress updates, job details, and debugging info
- **Real-time Progress:** Granular progress updates every 2 seconds (30% → 90%)
- **Structured Logging:** Python logging module with timestamps and log levels

### 📋 Logging

- New detailed log file: `/tmp/whisper-service-detailed.log`
- Job submit details: File path, size, language, model, queue size
- Real-time progress updates logged every 2 seconds
- Completion summary: Duration, transcript length, preview
- Error messages with full context

## v1.1.0 - 2026-01-31

### ✨ New Features

- **Job Cancellation:** Cancel running or queued jobs via API or Web UI
- **Stuck Job Detection:** Automatically detect and fail jobs that make no progress for >5 minutes
- **Transcript Display:** View and copy transcriptions directly in the Web UI
- **Process Tracking:** Track subprocess PID for better job management
- **Progress Updates:** Better progress tracking with last_update timestamp

### 🐛 Bug Fixes

- Fixed stuck jobs not being detected
- Improved process cleanup on job failure
- Better timeout handling (30 minutes max)

### 🔧 Improvements

- Added "cancelled" status for jobs
- Jobs check for stuck state every 30 seconds in worker thread
- Cancel button in UI for running/queued jobs
- Copy-to-clipboard button for completed transcripts
- Better error messages

### API Changes

**New Endpoints:**
- `POST /api/jobs/{job_id}/cancel` - Cancel a job

**Updated Models:**
- `TranscriptionJob` now includes:
  - `last_update: datetime` - Last progress update timestamp
  - `process_pid: int` - Subprocess PID
  - New status: `cancelled`

### Usage

**Cancel a job:**
```bash
curl -X POST http://localhost:8765/api/jobs/{job_id}/cancel
```

**Check if job is stuck:**
Jobs automatically fail if no progress for >5 minutes.

## v1.0.0 - 2026-01-31

### Initial Release

- REST API for transcription
- Web UI for job management
- Model selection
- Background job queue
- Auto-start via launchd
- Progress tracking
- Multiple model support
