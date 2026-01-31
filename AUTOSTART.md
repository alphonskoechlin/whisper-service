# Auto-Start Setup für Whisper Service

Der Whisper Service startet jetzt automatisch beim System-Boot via macOS launchd.

## ✅ Bereits eingerichtet

- **launchd Plist:** `~/Library/LaunchAgents/com.alphons.whisper-service.plist`
- **Status:** Service läuft automatisch
- **Port:** 8765
- **Web UI:** http://localhost:8765

## Service Management

### Status prüfen
```bash
launchctl list | grep whisper-service
```

### Service neustarten
```bash
launchctl kickstart -k gui/$(id -u)/com.alphons.whisper-service
```

### Service stoppen
```bash
launchctl stop com.alphons.whisper-service
```

### Service deaktivieren (kein Auto-Start mehr)
```bash
launchctl unload ~/Library/LaunchAgents/com.alphons.whisper-service.plist
```

### Service wieder aktivieren
```bash
launchctl load ~/Library/LaunchAgents/com.alphons.whisper-service.plist
```

## Logs

### Standard Output
```bash
tail -f /tmp/whisper-service-stdout.log
```

### Fehler
```bash
tail -f /tmp/whisper-service-stderr.log
```

### Beide zusammen
```bash
tail -f /tmp/whisper-service-*.log
```

## Troubleshooting

**Service startet nicht:**
```bash
# Logs checken
cat /tmp/whisper-service-stderr.log

# Manuell testen
cd ~/code/whisper-service
source venv/bin/activate
python main.py
```

**Port 8765 bereits belegt:**
```bash
# Prozess finden
lsof -i :8765

# Port in main.py ändern (uvicorn.run -> port=XXXX)
```

**Model nicht gefunden:**
```bash
# Models sind in ~/.cache/whisper/
ls -lh ~/.cache/whisper/

# Werden beim ersten Use automatisch heruntergeladen
```

## Quick Test

```bash
# Health check
curl http://localhost:8765/health

# Test mit Audio-File
echo '{"file_path": "/tmp/test.mp3", "language": "en"}' | \
curl -X POST http://localhost:8765/api/transcribe \
  -H "Content-Type: application/json" \
  -d @-

# Web UI öffnen
open http://localhost:8765
```

## Performance

**Transkriptions-Geschwindigkeit (CPU):**
- Roughly 1x realtime mit large-v3-turbo
- 16 Min Audio = ~16 Min Processing

**RAM Usage:**
- Service selbst: ~50 MB
- Whisper während Processing: 6-8 GB

**Empfehlungen:**
- Für kurze Audios (<5 Min): Perfekt
- Für lange Audios (>15 Min): Läuft im Background, kein Problem
- Mehrere Jobs: Werden nacheinander abgearbeitet (Queue)

## Integration

**Von überall im System nutzbar:**
```python
import requests

resp = requests.post("http://localhost:8765/api/transcribe", json={
    "file_path": "/path/to/audio.mp3",
    "language": "de"
})
job_id = resp.json()["job_id"]
print(f"Job submitted: {job_id}")
```

**Oder via curl:**
```bash
JOB_ID=$(curl -s -X POST http://localhost:8765/api/transcribe \
  -H "Content-Type: application/json" \
  -d '{"file_path": "/tmp/audio.mp3", "language": "de"}' | \
  jq -r '.job_id')

echo "Job ID: $JOB_ID"

# Warten auf Completion
while true; do
  STATUS=$(curl -s http://localhost:8765/api/jobs/$JOB_ID | jq -r '.status')
  if [ "$STATUS" = "completed" ]; then
    curl -s http://localhost:8765/api/jobs/$JOB_ID | jq -r '.result'
    break
  elif [ "$STATUS" = "failed" ]; then
    echo "Error!"
    break
  fi
  sleep 5
done
```

## Nächste Schritte

- [ ] GPU Support (wenn NVIDIA GPU vorhanden)
- [ ] Model-Preloading beim Start
- [ ] Batch Processing
- [ ] WebSocket für Live Progress
- [ ] Speaker Diarization

Built with ❤️ by Alphons
