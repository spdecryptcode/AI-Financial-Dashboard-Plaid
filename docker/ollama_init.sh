#!/bin/sh
# One-shot service: pull models into the shared ollama volume then exit.
# Backend depends_on this completing (service_completed_successfully).

set -e

echo "[ollama_init] Pulling llama3.1:8b..."
ollama pull llama3.1:8b

echo "[ollama_init] Pulling qwen2.5:14b..."
ollama pull qwen2.5:14b

echo "[ollama_init] Done."
