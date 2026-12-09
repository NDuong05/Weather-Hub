# ERA-VN-3B cục bộ với Ollama

1. Trên Kaggle hoặc Colab, chọn GPU **T4 16 GB**, tải lên `ml/datasets/era_sft_train.jsonl` và `ml/datasets/era_sft_val.jsonl` (hoặc hai tệp JSONL tương ứng).
2. Mở `ml/notebooks/train_era_qwen25_3b.ipynb`, chọn **Run All**. Quá trình QLoRA mất khoảng **35 phút** trên T4.
3. Tải xuống tệp `era-vn-3b-Q4_K_M.gguf` (khoảng **2.0 GB**) và đặt vào thư mục `ml/ollama/`.
4. Trên Windows, cài Ollama nếu cần rồi chạy PowerShell:

   ```powershell
   .\ml\ollama\setup_era_ollama.ps1
   ```

   Script tạo model `weatherhub-era` và chạy smoke test tiếng Việt. Có thể truyền `-GgufPath` nếu tệp nằm nơi khác.

5. Kiểm tra `GET http://127.0.0.1:8000/api/v1/era/status`. Khi backend sẵn sàng, ERA tự chuyển từ **ERA ML Core** sang **ERA-3B cục bộ** khi phù hợp; trạng thái mong đợi là `mode: hybrid`.

Mô hình dùng được trên RTX 3050 Ti 4 GB VRAM (khoảng 2.4 GB VRAM, tùy Ollama và ngữ cảnh).
