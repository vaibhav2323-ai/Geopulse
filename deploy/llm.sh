#!/bin/sh
# llm.sh chat | embed : fetch the model file if it is missing, then serve it.
set -e
export OMP_WAIT_POLICY=passive   # threads that wait must not take the cores from the analyses
if [ "$1" = embed ]; then
  python3 /usr/local/bin/get_models.py embed /models/embed.gguf
  exec llama-server -m /models/embed.gguf --host 0.0.0.0 --port 8080 --embedding -c 16384 -b 2048 -ub 2048 -np 8 --cache-ram 0 -t "${LLM_THREADS:-2}"
fi
python3 /usr/local/bin/get_models.py chat /models/chat.gguf
# Without --cache-ram 0 the server keeps up to 8 GB of old prompts in memory.
exec llama-server -m /models/chat.gguf --host 0.0.0.0 --port 8080 -c "${LLM_CONTEXT:-16384}" -np 2 --cache-ram 0 -t "${LLM_THREADS:-$(nproc)}" --jinja
