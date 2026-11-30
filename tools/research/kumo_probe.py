"""Feasibility probe (kumo_ft_v1 §1): can Kumo-Tabular small take gradient steps on the GTX 1650 (4 GB)? Random data, no benchmark.

    artifacts/venvs/gpu/bin/python tools/research/kumo_probe.py artifacts/models/kumo_tabular_v1.0.1
"""
import time, sys
import torch
import sdm
import sdm.models.kumo.tabular.model as km
from pathlib import Path
KUMO = Path(sys.argv[1])
km.download_checkpoint = lambda repo_id, filename, revision=None, config_filename=None: str(KUMO / filename)
m = sdm.models.KumoTabular(task="classification", size="small", device="cuda")
net = next(iter(m.models.values()))
n_params = sum(p.numel() for p in net.parameters())
print(f"params {n_params/1e6:.1f}M, dtype {next(net.parameters()).dtype}")
net.train()
opt = torch.optim.AdamW(net.parameters(), lr=1e-5, weight_decay=0.0)
for rows, cols in ((256, 10), (512, 10), (1024, 10), (1024, 30), (2048, 20)):
    torch.cuda.reset_peak_memory_stats(); torch.cuda.empty_cache()
    try:
        n_ctx = int(rows * 0.75)
        x = torch.randn(rows, cols, device="cuda")
        y_all = (x[:, 0] + 0.5 * x[:, 1] > 0).long()
        mask = torch.zeros(cols, dtype=torch.bool, device="cuda")
        t = time.time()
        for step in range(3):
            opt.zero_grad(set_to_none=True)
            with torch.autocast("cuda", dtype=torch.float16):
                out = net(x=x, y=y_all[:n_ctx], categorical_mask=mask)
            loss = torch.nn.functional.cross_entropy(out.float()[..., :2], y_all[n_ctx:])
            loss.backward()
            opt.step()
        torch.cuda.synchronize()
        print(f"rows {rows} cols {cols}: out {tuple(out.shape)} loss {loss.item():.4f} "
              f"{(time.time()-t)/3:.2f}s/step peak {torch.cuda.max_memory_allocated()/2**30:.2f} GiB")
    except torch.OutOfMemoryError:
        print(f"rows {rows} cols {cols}: OUT OF MEMORY"); opt.zero_grad(set_to_none=True)
    except Exception as e:
        print(f"rows {rows} cols {cols}: {type(e).__name__}: {str(e)[:300]}"); break
