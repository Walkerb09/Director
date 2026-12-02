#!/usr/bin/env bash
# Fresh harness + browser test. Usage: bash tests_v080/run_ui_e2e.sh <port> <workdir>
set -euo pipefail
cd "$(dirname "$0")/.."
PORT=${1:-18993}; W=${2:-/tmp/claude-0/ui_run}
export AIOHTTP_NO_EXTENSIONS=1 MULTIDICT_NO_EXTENSIONS=1 YARL_NO_EXTENSIONS=1 FROZENLIST_NO_EXTENSIONS=1 PROPCACHE_NO_EXTENSIONS=1
export PYTHONPATH=${AIOHTTP_SITE:-}${AIOHTTP_SITE:+:}${PYTHONPATH:-}
rm -rf "$W"; mkdir -p "$W"
ffmpeg -nostdin -v error -y -i reference/studio_media/TEST_take.mp4 -frames:v 100 -map_metadata -1 -c:v libx264 -crf 18 -an "$W/maya_phone.mp4"
# 📝 Describe answers from a file here: the real Qwen hand-over would POST /free to an idle ComfyUI, which the
# fresh-models check below must not count (V0.9.35)
printf 'short dark hair, black NEW YORK 88 jersey, small silver hoop earrings' > "$W/describe_fake.txt"
export DIRECTOR_DESCRIBE_FAKE="$W/describe_fake.txt"
# 🎬 Make a film (V0.9.36): Qwen's film comes from this file here (outline + each shot's direction)
cat > "$W/film_fake.json" <<'FILM'
{"model_id": "Qwen/Qwen3-VL-8B-Instruct",
 "outline_reply": "{\"title\": \"Maya's Call\", \"logline\": \"Maya gets good news on the phone.\", \"shots\": [{\"seconds\": 5, \"framing\": \"medium\", \"people\": [\"Maya\"], \"place\": \"\", \"beat\": \"Maya paces with her phone to her ear.\", \"lines\": []}, {\"seconds\": 5, \"framing\": \"close_up\", \"people\": [\"Maya\"], \"place\": \"\", \"beat\": \"Maya stops and her face lights up.\", \"lines\": [{\"speaker\": \"Maya\", \"how\": \"laughing\", \"text\": \"No way, I got it!\"}]}]}",
 "shot_replies": ["{\"direction\": \"Maya paces from the left of the frame to the right, phone pressed to her ear, her free hand rubbing her neck. At once she turns and paces back.\"}",
                  "{\"direction\": \"Maya stops dead. At once her eyebrows shoot up and she says, laughing, \\\"No way, I got it!\\\" By the end she jumps on the spot.\"}"],
 "rewrite_replies": ["{\"direction\": \"Maya freezes mid-step. At once she spins to the camera and says, laughing, \\\"No way, I got it!\\\" By the end she punches the air with both fists.\"}"]}
FILM
export DIRECTOR_FILM_FAKE="$W/film_fake.json"
python3 tests_v080/harness.py "$PORT" "$W" > "$W/server.log" 2>&1 &
HPID=$!; trap 'kill $HPID 2>/dev/null || true' EXIT
for i in $(seq 1 40); do grep -q HARNESS_READY "$W/server.log" 2>/dev/null && break; sleep 0.5; done
python3 -u tests_v080/ui_e2e.py "http://127.0.0.1:$PORT" "$W" "$W/shots"
