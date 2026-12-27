"""A tiny random-weight Llama with a real tokenizer. It writes nonsense, and that is fine:
prefix reuse depends on tokens, not on what the model has learned."""
import sys

import gguf
import numpy as np

vocab, out = sys.argv[1], sys.argv[2]
r = gguf.GGUFReader(vocab)
D, H, L, F, C = 64, 4, 2, 128, 131072
w = gguf.GGUFWriter(out, "llama")
n = 0
for f in r.fields.values():
    if not f.name.startswith("tokenizer."): continue
    t = f.types[0]
    if t == gguf.GGUFValueType.ARRAY:
        v = f.contents()
        w.add_array(f.name, v)
        if f.name.endswith("ggml.tokens"): n = len(v)
    else: w.add_key_value(f.name, f.contents(), t)
w.add_name("random"); w.add_context_length(C); w.add_embedding_length(D); w.add_block_count(L)
w.add_feed_forward_length(F); w.add_head_count(H); w.add_head_count_kv(H); w.add_layer_norm_rms_eps(1e-5)
w.add_vocab_size(n); w.add_rope_dimension_count(D // H)
if not any(f.endswith("chat_template") for f in r.fields):
    w.add_chat_template("{% for m in messages %}<|{{ m['role'] }}|>\n{{ m['content'] }}\n{% endfor %}<|assistant|>\n")
g = np.random.default_rng(0)
def t(name, *shape): w.add_tensor(name, (g.standard_normal(shape) * 0.02).astype(np.float32))
t("token_embd.weight", n, D); t("output.weight", n, D); w.add_tensor("output_norm.weight", np.ones(D, np.float32))
for i in range(L):
    b = f"blk.{i}."
    for k in ("attn_q", "attn_k", "attn_v", "attn_output"): t(b + k + ".weight", D, D)
    t(b + "ffn_gate.weight", F, D); t(b + "ffn_up.weight", F, D); t(b + "ffn_down.weight", D, F)
    for k in ("attn_norm", "ffn_norm"): w.add_tensor(b + k + ".weight", np.ones(D, np.float32))
w.write_header_to_file(); w.write_kv_data_to_file(); w.write_tensors_to_file(); w.close(); print("vocab", n)
