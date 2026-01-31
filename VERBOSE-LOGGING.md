# Verbose Logging & Progress Updates

## 📋 Log Files

### 1. **Detailed Log** (empfohlen)
```bash
tail -f /tmp/whisper-service-detailed.log
```

Enthält:
- ✅ Job-Submit mit allen Details (File, Size, Language, Model)
- ✅ Granulare Progress-Updates alle 2 Sekunden
- ✅ Whisper-Prozess stdout in Echtzeit (wenn vorhanden)
- ✅ Completion-Status mit Transkript-Preview
- ✅ Error-Messages mit Stack-Traces

### 2. **Standard Output**
```bash
tail -f /tmp/whisper-service-stdout.log
```

FastAPI HTTP-Logs + Basic Info

### 3. **Standard Error**
```bash
tail -f /tmp/whisper-service-stderr.log
```

Nur Fehler und Warnings

## 📊 Progress Updates

**Granularität:** Updates alle 2 Sekunden  
**Range:** 30% → 90% während Whisper läuft  
**UI Poll Interval:** 2 Sekunden

### Beispiel Log-Output:

```
2026-01-31 11:49:18,139 [INFO] 📝 Job 0a890b03-38ec-4998-9ac9-457854ab80b8 queued
2026-01-31 11:49:18,140 [INFO]    File: /tmp/test-short.mp3
2026-01-31 11:49:18,140 [INFO]    Language: en
2026-01-31 11:49:18,140 [INFO]    Task: transcribe
2026-01-31 11:49:18,140 [INFO]    Queue size: 1
2026-01-31 11:49:18,141 [INFO] ================================================================================
2026-01-31 11:49:18,141 [INFO] 🎤 Starting job 0a890b03-38ec-4998-9ac9-457854ab80b8
2026-01-31 11:49:18,141 [INFO]    File: /tmp/test-short.mp3
2026-01-31 11:49:18,142 [INFO]    Size: 0.00 MB
2026-01-31 11:49:18,142 [INFO]    Model: large-v3-turbo
2026-01-31 11:49:18,142 [INFO] ================================================================================
2026-01-31 11:49:18,142 [INFO] 🎬 Running: /usr/local/bin/whisper /tmp/test-short.mp3 --model large-v3-turbo --output_format txt --output_dir /tmp --verbose True --language en
2026-01-31 11:49:18,161 [INFO] 📍 Process PID: 70875
2026-01-31 11:49:20,235 [INFO]    Progress: 32%
2026-01-31 11:49:22,235 [INFO]    Progress: 34%
2026-01-31 11:49:24,319 [INFO]    Progress: 36%
... (alle 2 Sekunden)
2026-01-31 11:50:15,123 [INFO] ================================================================================
2026-01-31 11:50:15,123 [INFO] ✅ Job 0a890b03-38ec-4998-9ac9-457854ab80b8 COMPLETED
2026-01-31 11:50:15,124 [INFO]    Duration: 57.23s
2026-01-31 11:50:15,124 [INFO]    Transcript length: 1523 characters
2026-01-31 11:50:15,124 [INFO]    First 100 chars: In the next 12 months, one single person will be able to do what used to require a team...
2026-01-31 11:50:15,125 [INFO] ================================================================================
```

## 🔧 Debugging

### Problem: Keine Whisper-Output-Lines

Whisper schreibt seinen Output nicht immer sofort (Buffering). Der Service zeigt trotzdem Progress-Updates basierend auf der Laufzeit.

### Problem: Job bleibt bei 30% stecken

Das ist normal am Anfang. Whisper lädt zuerst das Model, dann startet die Transkription. Progress-Updates kommen dann alle 2 Sekunden.

### Problem: Zu viele Logs

Du kannst die Granularität reduzieren in `main.py`:
```python
# Zeile ~240 - Progress Update Interval ändern
if current_time - last_progress_update > 5:  # 5 statt 2 Sekunden
```

## 📈 Performance-Metriken in Logs

Jeder Completed-Job zeigt:
- ⏱️  Duration (Gesamtzeit)
- 📏 Transcript length (Zeichen-Anzahl)
- 📄 File size (MB)
- 🎯 Model verwendet

## 🐛 Error-Logging

Bei Fehlern:
- Vollständiger Whisper-Command wird geloggt
- Last 20 lines von Whisper stdout
- Exception-Message mit Details
- Process PID für Debugging

## 💡 Tipps

**Live-Monitoring während Job läuft:**
```bash
# Terminal 1: Logs
tail -f /tmp/whisper-service-detailed.log | grep -E "Progress|COMPLETED|FAILED"

# Terminal 2: API Status
watch -n 2 'curl -s http://localhost:8765/api/jobs | jq ".jobs[] | {status, progress}"'
```

**Nur Error-Logs:**
```bash
tail -f /tmp/whisper-service-detailed.log | grep ERROR
```

**Job-Completions:**
```bash
tail -f /tmp/whisper-service-detailed.log | grep "COMPLETED"
```
