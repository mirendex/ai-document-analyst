FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:22-alpine AS builder
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .

# NEXT_PUBLIC_* values are inlined at build time, so they have to arrive here
# as build args rather than at container start.
ARG NEXT_PUBLIC_CHAT_MODEL
ARG NEXT_PUBLIC_MAX_FILES_PER_SESSION
ARG NEXT_PUBLIC_MAX_FILE_SIZE_MB

ENV NEXT_PUBLIC_BACKEND_URL=/api
ENV NEXT_PUBLIC_CHAT_MODEL=$NEXT_PUBLIC_CHAT_MODEL
ENV NEXT_PUBLIC_MAX_FILES_PER_SESSION=$NEXT_PUBLIC_MAX_FILES_PER_SESSION
ENV NEXT_PUBLIC_MAX_FILE_SIZE_MB=$NEXT_PUBLIC_MAX_FILE_SIZE_MB

RUN npm run build

FROM node:22-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production
COPY --from=builder /app/.next/standalone ./
COPY --from=builder /app/.next/static ./.next/static
COPY --from=builder /app/public ./public

EXPOSE 3000
CMD ["node", "server.js"]
