
FROM node:22-bookworm-slim

WORKDIR /app

# Install Python
RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 && \
    rm -rf /var/lib/apt/lists/*

# Install Node dependencies
COPY package*.json ./
RUN npm install

# Copy project files
COPY . .

# Build Next.js
RUN npm run build

ENV NODE_ENV=production
ENV PYTHON_BIN=python3

EXPOSE 10000

# Start Next.js on Render's assigned port
CMD ["sh", "-c", "npm run start -- -p ${PORT:-10000} -H 0.0.0.0"]
