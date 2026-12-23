import gc
import torch
from accelerate import Accelerator


# def setup_accelerate():
#     """Accelerate setting for optimize VRAM"""
#     try:
#         accelerator = Accelerator(
#             mixed_precision="fp16",
#             gradient_accumulation_steps=1,
#             log_with="tensorboard"
#         )
#         return accelerator
#     except Exception as e:
#         print(f"Error while setting Accelerate: {e}")
#         return None


# def optimize_for_v100():
#     """Optimization for Tesla V100"""
#     # Check VRAM
#     if torch.cuda.is_available() and torch.cuda.memory_reserved() > 0:
#         print(f"GPU: {torch.cuda.get_device_name(0)}")
#         print(f"VRAM: {torch.cuda.get_device_properties(0).total_memory / 1024 ** 3:.2f} GB")
#         print(f"VRAM usage: {torch.cuda.memory_allocated() / 1024 ** 3:.2f} GB")
#
#         # Cache clear
#         torch.cuda.empty_cache()
#
#         # Using of float16
#         torch.set_float32_matmul_precision('high')
#
#         return True
#     return False


def check_and_prepare_v100(required_gb: float = 9.0) -> bool:
    """Check for free VRAM on V100 and prepare the ENV."""
    if not torch.cuda.is_available():
        print("CUDA is not available!")
        return False

    # Clear the cache before the check
    gc.collect()
    torch.cuda.empty_cache()

    free_bytes, total_bytes = torch.cuda.mem_get_info(0)
    free_gb = free_bytes / (1024**3)
    total_gb = total_bytes / (1024**3)

    print(f"GPU: {torch.cuda.get_device_name(0)}")
    print(f"Free VRAM: {free_gb:.2f} GB / Total: {total_gb:.2f} GB")

    if free_gb < required_gb:
        print(
            f"⚠️ Out of memory! Needs at least {required_gb} GB, available"
            f" {free_gb:.2f} GB."
        )
        return False

    # Optimization for Tensor Cores on V100
    torch.set_float32_matmul_precision("high")
    return True
