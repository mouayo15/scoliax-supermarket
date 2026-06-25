# PrixProche

Compare supermarket prices near you (Lidl, Leclerc, Carrefour, Intermarché…).  
React Native + Expo frontend · FastAPI + PostgreSQL/PostGIS backend.

---

## Prerequisites

| Tool | Version |
|------|---------|
| Node.js | 18+ |
| Python | 3.11+ |
| Docker + Docker Compose | any recent version |
| Expo Go (phone) | latest from App Store / Play Store |

---

## Project structure

```
supermarche/
├── app/          # React Native (Expo SDK 56)
├── backend/      # FastAPI + SQLAlchemy
└── docker-compose.yml
```

---

## 1. Backend

### 1.1 Create the `.env` file

Create `backend/.env` (the file already exists — verify the values are correct):

```env
DATABASE_URL=postgresql://prixproche:prixproche@localhost:5432/prixproche
REDIS_URL=redis://localhost:6379/0
GEMINI_API_KEY=your_gemini_api_key_here
SECRET_KEY=change_me_in_production
```

> If you are using **Supabase** instead of a local DB, replace `DATABASE_URL` with your Supabase connection string.

### 1.2 Start the database and Redis

```bash
docker-compose up -d db redis
```

Wait a few seconds for the containers to be healthy.

### 1.3 Run migrations

```bash
cd backend
pip install -r requirements.txt
alembic upgrade head
```

### 1.4 (Optional) Seed sample data

```bash
python seed.py
```

### 1.5 Start the API server

**With Docker (recommended):**

```bash
docker-compose up -d backend
```

**Or directly with Python:**

```bash
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

The API is now available at **http://localhost:8000**.  
Interactive docs: **http://localhost:8000/docs**  
Admin dashboard: **http://localhost:8000/admin**

### 1.6 (Optional) Start Celery workers for scraping

```bash
docker-compose up -d celery_worker celery_beat
```

---

## 2. Mobile app

### 2.1 Install dependencies

```bash
cd app
npm install
```

### 2.2 Configure the API URL

Open `app/services/api.ts` and make sure the base URL points to your machine:

```ts
const BASE_URL = "http://YOUR_LOCAL_IP:8000";
```

> Use your **local network IP** (e.g. `192.168.1.42`), not `localhost`, so your phone can reach the server.  
> On Windows: run `ipconfig` and look for IPv4 Address.  
> On Mac/Linux: run `ifconfig` or `ip a`.

### 2.3 Start the Expo dev server

```bash
npx expo start
```

### 2.4 Open on your phone

1. Install **Expo Go** on your phone (iOS App Store or Google Play).
2. Make sure your phone and computer are on the **same Wi-Fi network**.
3. Scan the QR code shown in the terminal with Expo Go (Android) or the Camera app (iOS).

---

## 3. Start everything at once

```bash
# From the project root
docker-compose up -d          # starts DB + Redis + backend + Celery

cd app
npm install
npx expo start
```

---

## 4. Useful commands

| Command | Description |
|---------|-------------|
| `docker-compose logs -f backend` | Stream backend logs |
| `docker-compose down` | Stop all containers |
| `docker-compose down -v` | Stop and delete the database volume |
| `alembic revision --autogenerate -m "desc"` | Generate a new migration |
| `alembic upgrade head` | Apply pending migrations |
| `python seed.py` | Re-seed the database |
| `npx expo start --clear` | Start Expo and clear the cache |

---

## 5. Environment variables reference

| Variable | Description |
|----------|-------------|
| `DATABASE_URL` | PostgreSQL connection string |
| `REDIS_URL` | Redis connection string |
| `GEMINI_API_KEY` | Google Gemini API key (used by the scraper) |
| `SECRET_KEY` | JWT secret for auth |

---

## 6. Tech stack

**Mobile:** Expo SDK 56 · React Native · Expo Router · React Query · Leaflet (WebView) · react-native-maps  
**Backend:** FastAPI · SQLAlchemy · Alembic · PostgreSQL/PostGIS · Celery · Redis  
**Scraping:** Playwright · Google Gemini · Open Food Facts API
