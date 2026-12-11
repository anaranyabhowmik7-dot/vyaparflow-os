# VyaparFlow OS — Wholesale ERP, GST Billing & Digital Khata

## Run Locally on Windows (Recommended — Zero DLL Blocks)
1. **Start Backend (`backend/server.py`)**:
   ```powershell
   cd backend
   py server.py
   ```
   Starts at `http://127.0.0.1:8000` and initializes a clean `vyaparflow.db` SQLite database.

2. **Start Frontend (`frontend/`)**:
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
   Open `http://localhost:3000/signup` to register your wholesale business and start adding your own agencies, customers, and products (in `kg`, `litre`, `pcs`, `packet`, `bag`, `carton`, etc.).
