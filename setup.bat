@echo off
echo ========================================
echo  SAT-UNet — Virtual Environment Setup
echo ========================================

:: Create virtual environment
python -m venv sat_unet_env

:: Activate it
call sat_unet_env\Scripts\activate.bat

:: Upgrade pip
python -m pip install --upgrade pip

:: Install PyTorch with CUDA 11.8
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118

:: Install other dependencies
pip install nibabel SimpleITK scikit-image scipy pandas matplotlib seaborn tqdm

:: Verify
python -c "import torch; print('PyTorch:', torch.__version__); print('CUDA:', torch.cuda.is_available())"

echo.
echo ========================================
echo  Setup complete!
echo  To activate later: sat_unet_env\Scripts\activate.bat
echo  To train fold A:   python train.py --fold A
echo  To train fold B:   python train.py --fold B
echo ========================================
pause
