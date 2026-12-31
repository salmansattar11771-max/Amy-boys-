#!/usr/bin/env bash
# Opt-in. Builds gpu-burn at a pinned commit. Needs an NVIDIA driver and the CUDA toolkit (nvcc).
set -eu
cd "$(dirname "$0")"
for t in nvidia-smi nvcc git make; do
  command -v "$t" >/dev/null 2>&1 || { echo "[BLOCKED] $t nahi mila: NVIDIA/CUDA ke baghair gpu-burn nahi banta" >&2; exit 2; }
done
src="$(mktemp -d)"
git clone -q https://github.com/wilicc/gpu-burn "$src"
git -C "$src" checkout -q 0d19c94dcb2e9b6858b7586a4c327674cd67113b
make -C "$src"
mkdir -p Audit/tools
cp "$src"/gpu_burn "$src"/compare.fatbin Audit/tools/ 2>/dev/null || cp "$src"/gpu_burn "$src"/compare.ptx Audit/tools/
echo "[OK] Audit/tools/gpu_burn"
