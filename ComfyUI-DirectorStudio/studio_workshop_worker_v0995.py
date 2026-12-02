"""V0.9.95 🛠 Workshop: Qwen kept loaded for a chat. Runs in the Qwen environment (h3-qwen36-venv for Qwen3.6).

usage: python -I studio_workshop_worker_v0995.py MODEL_ID
Reads one JSON request per line on stdin:
  {"cmd": "ask", "id": "...", "messages": [{"role": "system"|"user"|"assistant", "text": "...", "images": ["/path.png", ...]}],
   "max_new_tokens": 2048, "think": false}
  {"cmd": "quit"}
Writes JSON lines on stdout: {"event": "ready"} once loaded, then for each ask {"id", "delta": "..."} while it writes and
{"id", "done": true, "reply": "..."} at the end ({"id", "error": "..."} on failure). It only ever writes text: it reads no
files but the pictures it is given and runs nothing."""
import json, sys, threading


def say(obj):
    sys.stdout.write(json.dumps(obj) + '\n'); sys.stdout.flush()


def main():
    model_id = sys.argv[1]
    import torch, transformers
    from transformers import AutoProcessor, TextIteratorStreamer
    new = any(k in model_id.lower() for k in ('qwen3.5', 'qwen3.6', 'qwen3.8'))
    Model = ((getattr(transformers, 'AutoModelForMultimodalLM', None) or getattr(transformers, 'AutoModelForImageTextToText'))
             if new else transformers.Qwen3VLForConditionalGeneration)
    if not torch.cuda.is_available(): say({'event': 'error', 'error': 'QWEN_CUDA_UNAVAILABLE'}); return
    processor = AutoProcessor.from_pretrained(model_id)
    model = Model.from_pretrained(model_id, dtype=torch.bfloat16, device_map={'': 0}, attn_implementation='sdpa'); model.eval()
    say({'event': 'ready', 'model_id': model_id})
    from PIL import Image
    for line in sys.stdin:
        try: req = json.loads(line)
        except Exception: continue
        if req.get('cmd') == 'quit': break
        if req.get('cmd') != 'ask': continue
        rid = req.get('id')
        try:
            msgs = []
            for m in req.get('messages') or []:
                content = [{'type': 'image', 'image': Image.open(p).convert('RGB')} for p in (m.get('images') or [])]
                content.append({'type': 'text', 'text': str(m.get('text') or '')})
                msgs.append({'role': m.get('role') or 'user', 'content': content})
            tk = {'enable_thinking': bool(req.get('think'))} if new else {}
            inp = processor.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors='pt', **tk)
            inp.pop('token_type_ids', None)
            streamer = TextIteratorStreamer(processor.tokenizer if hasattr(processor, 'tokenizer') else processor, skip_prompt=True,
                                            skip_special_tokens=True)
            kw = dict(**inp.to(model.device), max_new_tokens=int(req.get('max_new_tokens') or 2048), do_sample=False,
                      repetition_penalty=1.05, streamer=streamer)
            err = {}
            def gen():
                try:
                    with torch.inference_mode(): model.generate(**kw)
                except Exception as e: err['e'] = e; streamer.end()
            th = threading.Thread(target=gen, daemon=True); th.start()
            parts = []
            for piece in streamer:
                if piece: parts.append(piece); say({'id': rid, 'delta': piece})
            th.join()
            if err: raise err['e']
            say({'id': rid, 'done': True, 'reply': ''.join(parts).strip()})
            del inp
            torch.cuda.empty_cache()
        except Exception as e:
            say({'id': rid, 'error': f'{type(e).__name__}: {e}'[:600]})
            try: torch.cuda.empty_cache()
            except Exception: pass


if __name__ == '__main__':
    main()
