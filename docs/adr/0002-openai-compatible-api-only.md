# VLM との通信は OpenAI 互換 API（/v1/chat/completions）に統一する

Ollama 固有 API は使わない。Ollama・LM Studio・vLLM・llama.cpp server のいずれも OpenAI 互換エンドポイントを持つため、エンドポイント URL とモデル名の設定だけで推論エンジンを差し替えられる。既定は Ollama（`http://localhost:11434/v1`）。構造化出力は `response_format` を優先し、非対応エンジンではプロンプト指示＋スキーマ検証で補う。
