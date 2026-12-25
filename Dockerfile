FROM node:22-alpine AS frontend
WORKDIR /src
COPY package*.json ./
RUN npm ci --ignore-scripts
COPY version.json accident.tsx reports.tsx header.tsx heatmap.tsx his_connect.tsx web.tsx flow.tsx style.css index.html tsconfig.json ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY version.json accident.py his_connect.py reports.py main.py engine.py flow.py instrument.py ./
COPY sql ./sql
COPY --from=frontend /src/dist ./dist
USER 10001
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8000","--workers","1","--no-access-log"]
