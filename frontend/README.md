# PaySplit Web Frontend (React + Vite + TypeScript)

## Setup
```powershell
cd frontend
Copy-Item .env.example .env.local
# Fill in VITE_API_URL, VITE_SUPABASE_URL, and VITE_SUPABASE_ANON_KEY
npm install
npm run dev
```

Open `http://localhost:5173`.

## Build
```powershell
npm run build
```

Includes `vercel.json` SPA rewrites for deployment on Vercel.
