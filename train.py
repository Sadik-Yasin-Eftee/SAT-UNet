"""
SAT-UNet — Local Windows Training Script
Run in virtual environment:  python train.py --fold A
"""
import os, sys, json, time, random, glob, math, warnings, argparse
os.environ.setdefault('PYTORCH_CUDA_ALLOC_CONF', 'expandable_segments:True')
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path
from tqdm import tqdm

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import Dataset, DataLoader
import torchvision.transforms.functional as TF

import nibabel as nib
from scipy.ndimage import distance_transform_edt

warnings.filterwarnings('ignore')

# ══════════════════════════════════════════════════════════════════════════════
# CONFIG
# ══════════════════════════════════════════════════════════════════════════════
def get_config(fold, fast_mode):
    _base = Path(__file__).parent
    return {
        # ── Paths ──────────────────────────────────────────────────────────
        'data_root':    str(_base / 'Dataset' / 'MnM'),
        'ckpt_dir':     str(_base / 'Checkpoints'),
        'results_dir':  str(_base / 'Results'),

        # ── Experiment ────────────────────────────────────────────────────
        'fold':         fold,
        'all_vendors':  ['A', 'B', 'C', 'D'],
        'seed':         42,

        # ── Training ──────────────────────────────────────────────────────
        'epochs':       75 if fast_mode else 150,
        'warmup_epochs':5,
        'batch_size':   16,
        'lr':           1e-3,
        'weight_decay': 1e-4,
        'patience':     30,
        'es_min_epoch': 50,
        'min_delta':    1e-4,
        'save_every':   10,
        'resume':       True,

        # ── Model ─────────────────────────────────────────────────────────
        'num_classes':  4,
        'base_ch':      64,
        'attn_ch':      16,
        'adaptive_tv':  True,

        # ── Loss ──────────────────────────────────────────────────────────
        'lambda_tv':    0.05,
        'lambda_ce':    1.0,
        # class weights: bg low, MYO high (thinnest structure)
        'ce_weights':   [0.2, 1.5, 2.5, 1.5],

        # ── Data ──────────────────────────────────────────────────────────
        'img_size':     256,
        'num_workers':  2,
        'use_amp':      True,
    }

VENDOR_NAME = {'A': 'Siemens', 'B': 'Philips', 'C': 'GE', 'D': 'Canon'}

# ══════════════════════════════════════════════════════════════════════════════
# REPRODUCIBILITY
# ══════════════════════════════════════════════════════════════════════════════
def set_seed(s):
    random.seed(s); np.random.seed(s)
    torch.manual_seed(s)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(s)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark     = True

# ══════════════════════════════════════════════════════════════════════════════
# DATASET
# ══════════════════════════════════════════════════════════════════════════════
def discover_patients(data_root):
    root = Path(data_root)
    patients = {}
    vendor_lookup = {}
    frame_lookup  = {}   # pid -> {'ed': int, 'es': int}

    csv_candidates = list(root.rglob('*.csv'))
    if csv_candidates:
        try:
            df = pd.read_csv(csv_candidates[0])
            id_col  = next((c for c in df.columns if 'code' in c.lower() or 'id' in c.lower()), df.columns[0])
            ven_col = next((c for c in df.columns if 'vendor' in c.lower()), None)
            ed_col  = next((c for c in df.columns if c.strip().upper() == 'ED'), None)
            es_col  = next((c for c in df.columns if c.strip().upper() == 'ES'), None)
            if ven_col:
                norm = {'SIEMENS':'A','PHILIPS':'B','GE':'C','CANON':'D',
                        'A':'A','B':'B','C':'C','D':'D'}
                for _, row in df.iterrows():
                    pid = str(row[id_col]).strip()
                    v   = str(row[ven_col]).strip().upper()
                    vendor_lookup[pid] = norm.get(v, 'A')
                    if ed_col and es_col:
                        try:
                            frame_lookup[pid] = {
                                'ed': int(row[ed_col]),
                                'es': int(row[es_col]),
                            }
                        except (ValueError, TypeError):
                            pass
                print(f"✓ Loaded vendor metadata: {len(vendor_lookup)} entries  "
                      f"(ED/ES frames: {len(frame_lookup)})")
        except Exception as e:
            print(f"  CSV parse failed: {e}")

    # Include Training (Labeled + Unlabeled), Validation, and Testing
    for split in ['Training', 'Validation', 'Testing']:
        for sub in ['Labeled', '']:
            base = root / split / sub if sub else root / split
            if not base.exists():
                continue
            for patient_dir in sorted(base.iterdir()):
                if not patient_dir.is_dir():
                    continue
                sa_files = sorted(patient_dir.glob('*_sa.nii'))
                gt_files = sorted(patient_dir.glob('*_sa_gt.nii'))
                if not sa_files or not gt_files:
                    continue
                pid = patient_dir.name
                v   = vendor_lookup.get(pid, 'A')
                patients[pid] = {
                    'path':  patient_dir,
                    'vendor': v,
                    'split':  split,
                    'ed':    frame_lookup.get(pid, {}).get('ed', 0),
                    'es':    frame_lookup.get(pid, {}).get('es', -1),
                }

    return patients


def preprocess(img_np, lbl_np, img_size):
    p1, p99 = np.percentile(img_np, 1), np.percentile(img_np, 99)
    img_np  = np.clip((img_np - p1) / (p99 - p1 + 1e-8), 0, 1).astype(np.float32)

    def _crop_pad(arr, target):
        h, w = arr.shape[-2], arr.shape[-1]
        ph = max(0, target - h); pw = max(0, target - w)
        pad = [(0,0)]*(arr.ndim-2) + [(ph//2, ph-ph//2), (pw//2, pw-pw//2)]
        arr = np.pad(arr, pad)
        h, w = arr.shape[-2], arr.shape[-1]
        sh, sw = (h-target)//2, (w-target)//2
        slices = [slice(None)]*(arr.ndim-2) + [slice(sh,sh+target), slice(sw,sw+target)]
        return arr[tuple(slices)]

    return _crop_pad(img_np, img_size), _crop_pad(lbl_np, img_size)


class MnMsDataset(Dataset):
    def __init__(self, patient_list, cfg, augment=False):
        self.cfg     = cfg
        self.augment = augment
        self.samples = []
        self._load(patient_list)

    def _load(self, patient_list):
        for info in tqdm(patient_list, desc='Loading slices', leave=False):
            p        = info['path']
            sa_files = sorted(p.glob('*_sa.nii'))
            gt_files = sorted(p.glob('*_sa_gt.nii'))
            if not sa_files or not gt_files:
                continue
            try:
                img_vol = nib.load(str(sa_files[0])).get_fdata(dtype=np.float32)
                lbl_vol = nib.load(str(gt_files[0])).get_fdata(dtype=np.float32).astype(np.int64)
            except Exception as e:
                print(f"  Skipping {p.name}: {e}"); continue

            ndim = img_vol.ndim
            n_t  = img_vol.shape[3] if ndim == 4 else 1
            # Use actual ED/ES indices from CSV; fall back to [0, last] if missing
            ed = info.get('ed', 0)
            es = info.get('es', -1)
            if es < 0: es = n_t - 1
            ed = min(ed, n_t - 1)
            es = min(es, n_t - 1)
            frames = list(dict.fromkeys([ed, es]))  # unique, order preserved

            for t in frames:
                vol = img_vol[..., t] if ndim == 4 else img_vol
                lbl = lbl_vol[..., t] if lbl_vol.ndim == 4 else lbl_vol
                vol = np.transpose(vol, (2,0,1))
                lbl = np.transpose(lbl, (2,0,1))
                vol, lbl = preprocess(vol, lbl, self.cfg['img_size'])
                for z in range(vol.shape[0]):
                    if vol[z].max() < 0.01: continue
                    if lbl[z].max() == 0: continue  # skip background-only slices
                    self.samples.append((vol[z].copy(), lbl[z].copy()))

    def __len__(self): return len(self.samples)

    def __getitem__(self, idx):
        img, lbl  = self.samples[idx]
        img_t     = torch.from_numpy(img).unsqueeze(0).float()
        lbl_t     = torch.from_numpy(lbl).long()
        if self.augment:
            img_t, lbl_t = self._aug(img_t, lbl_t)
        return {'image': img_t, 'label': lbl_t}

    def _aug(self, img, lbl):
        lbl4 = lbl.unsqueeze(0).float()
        if random.random() > 0.5:
            img = TF.hflip(img); lbl4 = TF.hflip(lbl4)
        if random.random() > 0.5:
            img = TF.vflip(img); lbl4 = TF.vflip(lbl4)
        if random.random() > 0.5:
            angle = random.uniform(-15, 15)
            img  = TF.rotate(img,  angle)
            lbl4 = TF.rotate(lbl4, angle,
                             interpolation=TF.InterpolationMode.NEAREST)
        scale = random.uniform(0.9, 1.1)
        img   = torch.clamp(img * scale, 0, 1)
        return img, lbl4.squeeze(0).long()


def build_dataloaders(cfg, all_patients):
    train_vendors = [v for v in cfg['all_vendors'] if v != cfg['fold']]
    by_vendor     = {'A':[], 'B':[], 'C':[], 'D':[]}
    for pid, info in all_patients.items():
        v = info['vendor']
        if v in by_vendor:
            by_vendor[v].append(info)

    test_list  = by_vendor[cfg['fold']]
    train_val  = []
    for v in train_vendors:
        train_val.extend(by_vendor[v])

    random.shuffle(train_val)
    val_n      = max(1, int(0.2 * len(train_val)))
    val_list   = train_val[:val_n]
    train_list = train_val[val_n:]

    print(f"  Patients → train:{len(train_list)}  val:{len(val_list)}  test:{len(test_list)}")

    train_ds = MnMsDataset(train_list, cfg, augment=True)
    val_ds   = MnMsDataset(val_list,   cfg, augment=False)
    test_ds  = MnMsDataset(test_list,  cfg, augment=False)

    print(f"  Slices  → train:{len(train_ds)}  val:{len(val_ds)}  test:{len(test_ds)}")

    nw = cfg['num_workers']
    kw = dict(batch_size=cfg['batch_size'], num_workers=nw,
              pin_memory=True, persistent_workers=nw > 0,
              prefetch_factor=2 if nw > 0 else None)
    return (DataLoader(train_ds, shuffle=True,  **kw),
            DataLoader(val_ds,   shuffle=False, **kw),
            DataLoader(test_ds,  shuffle=False, **kw))

# ══════════════════════════════════════════════════════════════════════════════
# MODEL
# ══════════════════════════════════════════════════════════════════════════════
class DoubleConv(nn.Module):
    def __init__(self, in_c, out_c):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(in_c, out_c, 3, padding=1, bias=False),
            nn.BatchNorm2d(out_c), nn.ReLU(inplace=True),
            nn.Conv2d(out_c, out_c, 3, padding=1, bias=False),
            nn.BatchNorm2d(out_c), nn.ReLU(inplace=True))
    def forward(self, x): return self.net(x)

class Down(nn.Module):
    def __init__(self, in_c, out_c):
        super().__init__()
        self.net = nn.Sequential(nn.MaxPool2d(2), DoubleConv(in_c, out_c))
    def forward(self, x): return self.net(x)

class Up(nn.Module):
    def __init__(self, in_c, out_c):
        super().__init__()
        self.up   = nn.Upsample(scale_factor=2, mode='bilinear', align_corners=True)
        self.conv = DoubleConv(in_c, out_c)
    def forward(self, x, skip):
        x = self.up(x)
        if x.shape[2:] != skip.shape[2:]:
            x = F.interpolate(x, size=skip.shape[2:], mode='bilinear', align_corners=True)
        return self.conv(torch.cat([skip, x], dim=1))

class AdaptiveTVHead(nn.Module):
    def __init__(self, in_c, mid_c=16):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(in_c, mid_c, 3, padding=1, bias=False),
            nn.BatchNorm2d(mid_c), nn.ReLU(inplace=True),
            nn.Conv2d(mid_c, 1, 3, padding=1, bias=False),
            nn.Sigmoid())
    def forward(self, x): return self.net(x)

class SATUNet(nn.Module):
    def __init__(self, in_c=1, num_classes=4, base=64, adaptive_tv=True, attn_ch=16):
        super().__init__()
        self.adaptive_tv = adaptive_tv
        b = base
        self.enc1 = DoubleConv(in_c, b)
        self.enc2 = Down(b,   b*2)
        self.enc3 = Down(b*2, b*4)
        self.enc4 = Down(b*4, b*8)
        self.bot  = Down(b*8, b*16)
        self.dec4 = Up(b*16+b*8, b*8)
        self.dec3 = Up(b*8 +b*4, b*4)
        self.dec2 = Up(b*4 +b*2, b*2)
        self.dec1 = Up(b*2 +b,   b)
        self.out  = nn.Conv2d(b, num_classes, 1)
        if adaptive_tv:
            self.tv_head = AdaptiveTVHead(b, attn_ch)

    def forward(self, x):
        e1 = self.enc1(x)
        e2 = self.enc2(e1)
        e3 = self.enc3(e2)
        e4 = self.enc4(e3)
        bt = self.bot(e4)
        d4 = self.dec4(bt, e4)
        d3 = self.dec3(d4, e3)
        d2 = self.dec2(d3, e2)
        d1 = self.dec1(d2, e1)
        logits = self.out(d1)
        wmap   = self.tv_head(d1) if self.adaptive_tv else None
        return {'logits': logits, 'weight_map': wmap}

# ══════════════════════════════════════════════════════════════════════════════
# LOSS
# ══════════════════════════════════════════════════════════════════════════════
def dice_loss(pred_soft, target_oh, smooth=1e-6):
    # Foreground classes only (skip class 0 / background)
    inter = (pred_soft[:, 1:] * target_oh[:, 1:]).sum(dim=(2, 3))
    denom = (pred_soft[:, 1:] + target_oh[:, 1:]).sum(dim=(2, 3))
    return 1 - ((2 * inter + smooth) / (denom + smooth)).mean()

def sat_tv_loss(pred_soft, weight_map=None):
    dx = torch.abs(pred_soft[:,:,:,1:] - pred_soft[:,:,:,:-1])
    dy = torch.abs(pred_soft[:,:,1:,:] - pred_soft[:,:,:-1,:])
    if weight_map is not None:
        dx = dx * weight_map[:,:,:,:dx.shape[3]]
        dy = dy * weight_map[:,:,:dy.shape[2],:]
    return (dx.mean() + dy.mean()) / 2

class CombinedLoss(nn.Module):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        w = torch.tensor(cfg['ce_weights'], dtype=torch.float32)
        self.register_buffer('ce_w', w)

    def forward(self, out, target):
        logits    = out['logits']
        wmap      = out['weight_map']
        pred_s    = F.softmax(logits, dim=1)
        target_oh = F.one_hot(target, self.cfg['num_classes']).permute(0,3,1,2).float()
        l_dice    = dice_loss(pred_s, target_oh)
        l_tv      = sat_tv_loss(pred_s, wmap)
        l_ce      = F.cross_entropy(logits, target, weight=self.ce_w.to(logits.device))
        lam_tv    = self.cfg['lambda_tv'] if self.cfg['adaptive_tv'] else 0.0
        total     = l_dice + self.cfg['lambda_ce'] * l_ce + lam_tv * l_tv
        return {'total': total, 'dice': l_dice, 'ce': l_ce, 'tv': l_tv}

# ══════════════════════════════════════════════════════════════════════════════
# METRICS
# ══════════════════════════════════════════════════════════════════════════════
def dice_score(pred, target, num_classes):
    scores = {}
    for c in range(1, num_classes):
        p = (pred == c).astype(float)
        t = (target == c).astype(float)
        inter = (p * t).sum()
        denom = p.sum() + t.sum()
        if denom == 0:
            scores[c] = float('nan')  # both empty — skip this slice/class
        else:
            scores[c] = float((2 * inter) / denom)
    return scores

def hd95_score(pred, target, num_classes):
    scores = {}
    for c in range(1, num_classes):
        p = (pred == c).astype(bool)
        t = (target == c).astype(bool)
        if not p.any() or not t.any():
            scores[c] = float('nan'); continue
        dp = distance_transform_edt(~p)
        dt = distance_transform_edt(~t)
        scores[c] = float(np.percentile(
            np.concatenate([dp[t].flatten(), dt[p].flatten()]), 95))
    return scores

@torch.no_grad()
def evaluate(model, loader, cfg, device):
    model.eval()
    CLASS = {1:'LV', 2:'MYO', 3:'RV'}
    dices = {c: [] for c in range(1, cfg['num_classes'])}
    hd95s = {c: [] for c in range(1, cfg['num_classes'])}
    for batch in tqdm(loader, desc='Evaluating', leave=False):
        imgs  = batch['image'].to(device)
        labs  = batch['label'].cpu().numpy()
        with torch.cuda.amp.autocast(enabled=cfg['use_amp']):
            out = model(imgs)
        preds = out['logits'].argmax(1).cpu().numpy()
        for i in range(preds.shape[0]):
            d = dice_score(preds[i], labs[i], cfg['num_classes'])
            h = hd95_score(preds[i], labs[i], cfg['num_classes'])
            for c in range(1, cfg['num_classes']):
                dices[c].append(d[c]); hd95s[c].append(h[c])
    results = {}
    for c, name in CLASS.items():
        results[name] = {'DSC': float(np.nanmean(dices[c])),
                         'HD95': float(np.nanmean(hd95s[c]))}
    results['Mean_DSC']  = float(np.mean([results[n]['DSC']  for n in CLASS.values()]))
    results['Mean_HD95'] = float(np.nanmean([results[n]['HD95'] for n in CLASS.values()]))
    return results

# ══════════════════════════════════════════════════════════════════════════════
# CHECKPOINTS
# ══════════════════════════════════════════════════════════════════════════════
def ckpt_path(cfg, fold, tag):
    return os.path.join(cfg['ckpt_dir'], f'fold_{fold}_{tag}.pt')

def save_ckpt(state, cfg, fold, tag):
    p  = ckpt_path(cfg, fold, tag)
    torch.save(state, p)
    kb = os.path.getsize(p)/1024
    print(f"  💾 Saved → {p}  ({kb:.0f} KB)")

def build_state(model, optimizer, scaler, epoch, best_dice, history, no_improve, cfg):
    return dict(epoch=epoch, model_state=model.state_dict(),
                optimizer_state=optimizer.state_dict(),
                scaler_state=scaler.state_dict(),
                best_dice=best_dice, history=history,
                no_improve=no_improve, fold=cfg['fold'], cfg=cfg)

def find_latest_ckpt(cfg, device):
    best_p   = ckpt_path(cfg, cfg['fold'], 'best')
    periodic = sorted(glob.glob(ckpt_path(cfg, cfg['fold'], 'epoch_*')))
    candidates = []
    if os.path.exists(best_p):
        ck = torch.load(best_p, map_location='cpu')
        candidates.append((ck.get('epoch', 0), best_p))
    for p in periodic:
        try:
            ep = int(p.split('epoch_')[1].replace('.pt',''))
            candidates.append((ep, p))
        except: pass
    if not candidates: return None
    _, best_path = max(candidates, key=lambda x: x[0])
    ck = torch.load(best_path, map_location=device)
    print(f"  📂 Resuming from: {os.path.basename(best_path)}  "
          f"(epoch {ck['epoch']+1}  best_dice={ck.get('best_dice',0):.4f})")
    return ck

# ══════════════════════════════════════════════════════════════════════════════
# SCHEDULER
# ══════════════════════════════════════════════════════════════════════════════
class WarmupCosineLR:
    def __init__(self, optimizer, warmup_ep, total_ep, base_lr):
        self.opt = optimizer; self.warmup = warmup_ep
        self.total = total_ep; self.base_lr = base_lr
    def step(self, epoch):
        if epoch < self.warmup:
            scale = (epoch+1) / max(self.warmup, 1)
        else:
            prog  = (epoch - self.warmup) / max(self.total - self.warmup, 1)
            scale = 0.5 * (1 + math.cos(math.pi * prog))
        for g in self.opt.param_groups:
            g['lr'] = self.base_lr * scale

# ══════════════════════════════════════════════════════════════════════════════
# TRAINING EPOCH
# ══════════════════════════════════════════════════════════════════════════════
def run_epoch(model, loader, criterion, optimizer, scaler, device, cfg, training):
    model.train() if training else model.eval()
    tots = {'total': 0., 'dice': 0., 'ce': 0., 'tv': 0.}
    n    = 0
    ctx  = torch.enable_grad() if training else torch.no_grad()
    with ctx:
        for batch in loader:
            imgs = batch['image'].to(device, non_blocking=True)
            labs = batch['label'].to(device, non_blocking=True)
            if training:
                optimizer.zero_grad(set_to_none=True)
            with torch.cuda.amp.autocast(enabled=cfg['use_amp']):
                out = model(imgs)
                L   = criterion(out, labs)
            if training:
                scaler.scale(L['total']).backward()
                scaler.unscale_(optimizer)
                nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(optimizer); scaler.update()
            for k in tots:
                tots[k] += L[k].item()
            n += 1
    return {k: v/max(n,1) for k,v in tots.items()}

@torch.no_grad()
def quick_val_dice(model, loader, device, cfg):
    """Vectorized GPU dice — no per-sample CPU loop."""
    model.eval()
    C = cfg['num_classes']
    inter = torch.zeros(C, device=device)
    denom = torch.zeros(C, device=device)
    for batch in loader:
        imgs = batch['image'].to(device, non_blocking=True)
        labs = batch['label'].to(device, non_blocking=True)
        with torch.cuda.amp.autocast(enabled=cfg['use_amp']):
            out = model(imgs)
        pred = out['logits'].argmax(1)                          # [B,H,W]
        for c in range(1, C):
            p = (pred == c)
            t = (labs  == c)
            inter[c] += (p & t).sum()
            denom[c] += p.sum() + t.sum()
    dice_per_class = (2 * inter[1:] + 1e-6) / (denom[1:] + 1e-6)
    return float(dice_per_class.mean().item())

# ══════════════════════════════════════════════════════════════════════════════
# PLOTS
# ══════════════════════════════════════════════════════════════════════════════
def save_curves(history, best_dice, cfg):
    fig, axes = plt.subplots(1, 3, figsize=(15, 4))
    fold = cfg['fold']
    fig.suptitle(f'Training Curves — Fold {fold} ({VENDOR_NAME[fold]})',
                 fontsize=13, fontweight='bold')
    axes[0].plot(history['train_loss'], label='Train', color='steelblue')
    axes[0].plot(history['val_loss'],   label='Val',   color='darkorange')
    axes[0].set(title='Loss', xlabel='Epoch', ylabel='Loss')
    axes[0].legend(); axes[0].grid(alpha=0.3)
    axes[1].plot(history['val_dice'], label='Val Dice', color='seagreen')
    axes[1].axhline(best_dice, ls='--', color='red', alpha=0.7,
                    label=f'Best={best_dice:.4f}')
    axes[1].set(title='Validation Dice', xlabel='Epoch', ylabel='Dice')
    axes[1].legend(); axes[1].grid(alpha=0.3)
    axes[2].semilogy(history['lr'], color='purple')
    axes[2].set(title='Learning Rate', xlabel='Epoch', ylabel='LR')
    axes[2].grid(alpha=0.3)
    plt.tight_layout()
    p = os.path.join(cfg['results_dir'], f'fold_{fold}_curves.png')
    plt.savefig(p, dpi=150, bbox_inches='tight')
    plt.close()
    print(f"✓ Curves saved → {p}")

# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--fold',      default='A', choices=['A','B','C','D'])
    parser.add_argument('--fast',      action='store_true', help='75 epochs')
    parser.add_argument('--full',      action='store_true', help='150 epochs')
    args = parser.parse_args()

    fast_mode = not args.full
    cfg       = get_config(args.fold, fast_mode)
    cfg['train_vendors'] = [v for v in cfg['all_vendors'] if v != cfg['fold']]

    os.makedirs(cfg['ckpt_dir'],    exist_ok=True)
    os.makedirs(cfg['results_dir'], exist_ok=True)

    set_seed(cfg['seed'])
    DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

    print("=" * 55)
    print(f"  Fold      : {cfg['fold']}  ({VENDOR_NAME[cfg['fold']]} — held out)")
    print(f"  Train on  : {cfg['train_vendors']}")
    print(f"  Epochs    : {cfg['epochs']}  ({'fast' if fast_mode else 'full'} mode)")
    print(f"  Device    : {DEVICE}")
    if torch.cuda.is_available():
        print(f"  GPU       : {torch.cuda.get_device_name(0)}")
        print(f"  VRAM      : {torch.cuda.get_device_properties(0).total_memory/1e9:.1f} GB")
    print("=" * 55)

    # ── Dataset ───────────────────────────────────────────────────────────
    print(f"\nScanning dataset: {cfg['data_root']}")
    all_patients = discover_patients(cfg['data_root'])
    if not all_patients:
        print("✗ No patients found. Check data_root in get_config().")
        sys.exit(1)

    from collections import Counter
    vc = Counter(info['vendor'] for info in all_patients.values())
    print(f"✓ {len(all_patients)} patients found:")
    for v in sorted(vc):
        print(f"  Vendor {v} ({VENDOR_NAME[v]:8s}): {vc[v]} patients")

    # ── Dataloaders ───────────────────────────────────────────────────────
    print(f"\nBuilding dataloaders...")
    train_loader, val_loader, test_loader = build_dataloaders(cfg, all_patients)

    # ── Model ─────────────────────────────────────────────────────────────
    model     = SATUNet(in_c=1, num_classes=cfg['num_classes'],
                        base=cfg['base_ch'], adaptive_tv=cfg['adaptive_tv'],
                        attn_ch=cfg['attn_ch']).to(DEVICE)
    criterion = CombinedLoss(cfg)
    optimizer = torch.optim.AdamW(model.parameters(),
                                  lr=cfg['lr'], weight_decay=cfg['weight_decay'])
    scheduler = WarmupCosineLR(optimizer, cfg['warmup_epochs'], cfg['epochs'], cfg['lr'])
    scaler    = torch.cuda.amp.GradScaler(enabled=cfg['use_amp'])

    total = sum(p.numel() for p in model.parameters())
    print(f"\n✓ Model built — {total/1e6:.2f}M params")

    # ── Resume ────────────────────────────────────────────────────────────
    start_ep   = 0
    best_dice  = 0.0
    no_improve = 0
    history    = {'train_loss':[], 'val_loss':[], 'val_dice':[], 'lr':[]}

    if cfg['resume']:
        ck = find_latest_ckpt(cfg, DEVICE)
        if ck:
            model.load_state_dict(ck['model_state'])
            optimizer.load_state_dict(ck['optimizer_state'])
            scaler.load_state_dict(ck['scaler_state'])
            start_ep   = ck['epoch'] + 1
            best_dice  = ck.get('best_dice', 0.0)
            no_improve = ck.get('no_improve', 0)
            history    = ck.get('history', history)
            print(f"✓ Resumed from epoch {start_ep}")
        else:
            print("✓ Starting fresh")

    if start_ep >= cfg['epochs']:
        print(f"✓ Fold {cfg['fold']} already complete. Running evaluation only.")
    else:
        # ── Training loop ─────────────────────────────────────────────────
        print(f"\nTraining fold={cfg['fold']} | epochs {start_ep+1}→{cfg['epochs']}")
        print("=" * 65)
        t0 = time.time()

        for epoch in range(start_ep, cfg['epochs']):
            scheduler.step(epoch)
            cur_lr = optimizer.param_groups[0]['lr']

            tr = run_epoch(model, train_loader, criterion, optimizer, scaler, DEVICE, cfg, training=True)
            torch.cuda.empty_cache()
            vl = run_epoch(model, val_loader,   criterion, optimizer, scaler, DEVICE, cfg, training=False)
            torch.cuda.empty_cache()
            vd = quick_val_dice(model, val_loader, DEVICE, cfg)
            torch.cuda.empty_cache()

            history['train_loss'].append(tr['total'])
            history['val_loss'].append(vl['total'])
            history['val_dice'].append(vd)
            history['lr'].append(cur_lr)

            elapsed = (time.time() - t0) / 60
            done    = epoch - start_ep + 1
            eta     = elapsed / done * (cfg['epochs'] - epoch - 1)

            print(f"Ep {epoch+1:>3}/{cfg['epochs']} | "
                  f"tr={tr['total']:.4f} vl={vl['total']:.4f} "
                  f"dice={vd:.4f} lr={cur_lr:.1e} | "
                  f"{elapsed:.0f}m / ETA {eta:.0f}m")

            if vd > best_dice + cfg['min_delta']:
                best_dice  = vd; no_improve = 0
                save_ckpt(build_state(model, optimizer, scaler,
                                      epoch, best_dice, history, no_improve, cfg),
                          cfg, cfg['fold'], 'best')
            else:
                no_improve += 1

            if (epoch+1) % cfg['save_every'] == 0:
                save_ckpt(build_state(model, optimizer, scaler,
                                      epoch, best_dice, history, no_improve, cfg),
                          cfg, cfg['fold'], f'epoch_{epoch+1}')

            past_min = (epoch + 1) >= cfg['es_min_epoch']
            if past_min and no_improve >= cfg['patience']:
                print(f"  ⏹  Early stopping at epoch {epoch+1} "
                      f"({no_improve} consecutive epochs with no improvement)")
                break

        print("=" * 65)
        print(f"✓ Training done | {(time.time()-t0)/60:.1f} min | best val Dice = {best_dice:.4f}")

    # ── Evaluation ────────────────────────────────────────────────────────
    best_p = ckpt_path(cfg, cfg['fold'], 'best')
    if os.path.exists(best_p):
        ck = torch.load(best_p, map_location=DEVICE)
        model.load_state_dict(ck['model_state'])
        print(f"\n✓ Loaded best checkpoint (epoch {ck['epoch']+1})")

    print(f"\nEvaluating on held-out vendor: {cfg['fold']} ({VENDOR_NAME[cfg['fold']]})")
    results = evaluate(model, test_loader, cfg, DEVICE)

    print(f"\n{'═'*42}")
    print(f"  Fold {cfg['fold']} ({VENDOR_NAME[cfg['fold']]}) — Test Results")
    print(f"{'─'*42}")
    for cls in ['LV', 'MYO', 'RV']:
        d = results[cls]['DSC']; h = results[cls]['HD95']
        print(f"  {cls:4s}  DSC = {d:.4f}   HD95 = {h:.2f} mm")
    print(f"{'─'*42}")
    print(f"  Mean  DSC = {results['Mean_DSC']:.4f}   HD95 = {results['Mean_HD95']:.2f} mm")
    print(f"{'═'*42}")

    results['fold']           = cfg['fold']
    results['vendor']         = VENDOR_NAME[cfg['fold']]
    results['best_val_dice']  = best_dice
    results['epochs_trained'] = len(history['val_dice'])

    out_json = os.path.join(cfg['results_dir'], f"fold_{cfg['fold']}_results.json")
    with open(out_json, 'w') as f:
        json.dump(results, f, indent=2)
    print(f"✓ Results saved → {out_json}")

    save_curves(history, best_dice, cfg)


if __name__ == '__main__':
    main()
