#!/bin/bash
# Quick transcribe helper for Whisper Service

set -e

API="http://localhost:8765"

if [ $# -lt 1 ]; then
    echo "Usage: $0 <audio-file> [language]"
    echo ""
    echo "Examples:"
    echo "  $0 audio.mp3"
    echo "  $0 audio.ogg de"
    echo "  $0 /tmp/voice-message.m4a en"
    exit 1
fi

FILE="$1"
LANG="${2:-}"

# Check if file exists
if [ ! -f "$FILE" ]; then
    echo "❌ File not found: $FILE"
    exit 1
fi

# Get absolute path
FILE=$(cd "$(dirname "$FILE")" && pwd)/$(basename "$FILE")

echo "🎤 Submitting transcription job..."
echo "   File: $FILE"
[ -n "$LANG" ] && echo "   Language: $LANG"

# Submit job
if [ -n "$LANG" ]; then
    RESPONSE=$(curl -s -X POST "$API/api/transcribe" \
        -H "Content-Type: application/json" \
        -d "{\"file_path\": \"$FILE\", \"language\": \"$LANG\"}")
else
    RESPONSE=$(curl -s -X POST "$API/api/transcribe" \
        -H "Content-Type: application/json" \
        -d "{\"file_path\": \"$FILE\"}")
fi

JOB_ID=$(echo "$RESPONSE" | jq -r '.job_id // empty')

if [ -z "$JOB_ID" ]; then
    echo "❌ Failed to submit job:"
    echo "$RESPONSE" | jq .
    exit 1
fi

echo "✅ Job submitted: $JOB_ID"
echo ""
echo "⏳ Waiting for completion..."

# Poll for result
while true; do
    JOB=$(curl -s "$API/api/jobs/$JOB_ID")
    STATUS=$(echo "$JOB" | jq -r '.status')
    PROGRESS=$(echo "$JOB" | jq -r '.progress')
    
    if [ "$STATUS" = "completed" ]; then
        echo ""
        echo "✅ Transcription completed!"
        echo ""
        echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
        echo "$JOB" | jq -r '.result'
        echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
        echo ""
        
        # Save to file
        OUTPUT="${FILE%.*}.txt"
        echo "$JOB" | jq -r '.result' > "$OUTPUT"
        echo "💾 Saved to: $OUTPUT"
        break
    elif [ "$STATUS" = "failed" ]; then
        echo ""
        echo "❌ Transcription failed:"
        echo "$JOB" | jq -r '.error'
        exit 1
    else
        # Show progress
        PERCENT=$(echo "$PROGRESS * 100" | bc | cut -d. -f1)
        printf "\r   Progress: %3d%% [$STATUS]" "$PERCENT"
    fi
    
    sleep 2
done
