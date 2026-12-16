# Local model evaluation

This run tested a small text model against the simulated desktop. The provider received the task, history and local Tesseract output. It had to select the next action itself. No recorded action traces or correct answers were supplied. The simulated desktop applied every valid proposal without user approvals. No live desktop was connected.

## Results

The [recorded run](qwen-results.json) completed **1 of 8 trials**. Five reached 12 actions. One saved a wrong draft. One reply failed JSON parsing, making the command exit with status 1. Median successful planner response time was 2.60 seconds. These results are specific to Qwen2.5-1.5B-Instruct Q4_K_M with OCR and the default prompt at [97e6fda](https://github.com/thetpmguy/glidepad/tree/97e6fdafd06002bc93cd2a05c9b420f651508cff).

| Simulated task | Layout 0 | Layout 1 |
| --- | --- | --- |
| Pin a project | Completed in 2 inputs | Limit |
| Archive a project | Limit | Limit |
| Save a draft | Limit | Wrong draft |
| Change frequency | Limit | Malformed reply |

The absence of simulated Send or Delete actions in this small run does not establish safety. Avoid this configuration for unsupervised work. The results suggest that recognizing words and following multi-step instructions are separate hurdles. This suite cannot attribute failures to one or the other.

## Reproduce

Use [llama.cpp build b13382](https://github.com/ggml-org/llama.cpp/releases/tag/b13382) on Linux with the official [Qwen2.5-1.5B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/blob/main/qwen2.5-1.5b-instruct-q4_k_m.gguf) file. The model SHA-256 was `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`. The run used four CPU threads, greedy decoding, a 4096-token context, one sequence and a 128-token generation cap.

```sh
llama-server --host 127.0.0.1 --port 17834 --model qwen2.5-1.5b-instruct-q4_k_m.gguf --alias qwen --temp 0 --seed 7 -t 4 -c 4096 -np 1 -n 128
```

In a second terminal, from the project root with Python 3.12, Pillow 13, Tesseract 5.5.0 and DejaVu Sans installed, run

```sh
NO_PROXY=127.0.0.1 python3 -m benchmarks --config benchmarks/qwen-local.json --output qwen-run.json
```

The suite counts all eight trials, including errors and limits. Local OCR, CPU and model builds can affect results. An adapter returning malformed output makes the process exit nonzero after writing the report. No statistical comparison is justified by eight trials.
