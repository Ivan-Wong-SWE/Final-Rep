# syntax=docker/dockerfile:1

FROM node:24-alpine AS builder

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY public ./public
COPY src ./src
COPY tsconfig.json ./

# Public client configuration supplied at build time; never pass server secrets here.
ARG REACT_APP_API_URL=http://localhost:8000
ARG REACT_APP_SUPABASE_URL=""
ARG REACT_APP_SUPABASE_KEY=""

# CI=false avoids failing the container build on pre-existing ESLint warnings
# (src/api_endpoint.ts and src/pages/exercise_history.tsx) until they are
# cleaned up in a dedicated frontend change.
ENV REACT_APP_API_URL=$REACT_APP_API_URL \
    REACT_APP_SUPABASE_URL=$REACT_APP_SUPABASE_URL \
    REACT_APP_SUPABASE_KEY=$REACT_APP_SUPABASE_KEY \
    CI=false

RUN npm run build


FROM nginx:1.27-alpine AS runtime

COPY nginx.conf /etc/nginx/nginx.conf
COPY --from=builder /app/build /usr/share/nginx/html

USER nginx

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget --quiet --tries=1 --spider http://127.0.0.1:8080/healthz || exit 1

CMD ["nginx", "-g", "daemon off;"]
