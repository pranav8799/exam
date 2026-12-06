FROM node:20-alpine AS builder
WORKDIR /app

COPY package*.json ./
RUN npm install

# Where Super Admins are sent to sign in (the separate Super Admin app), e.g. https://superadmin.example.com
ARG VITE_SUPERADMIN_URL
ENV VITE_SUPERADMIN_URL=$VITE_SUPERADMIN_URL

# Error tracking (Sentry). Empty DSN = off. A frontend DSN is public by design: it can only send events.
ARG VITE_SENTRY_DSN
ARG VITE_SENTRY_ENVIRONMENT=production
ENV VITE_SENTRY_DSN=$VITE_SENTRY_DSN
ENV VITE_SENTRY_ENVIRONMENT=$VITE_SENTRY_ENVIRONMENT

# Clerk (Google sign-in). Must be the same Clerk instance as the API's CLERK_SECRET_KEY, or every sign-in is
# rejected. Publishable keys are public. Override with a build arg (Railway passes the service variable).
ARG VITE_CLERK_PUBLISHABLE_KEY=pk_test_YW1hemVkLXN0YXJsaW5nLTQ2LmNsZXJrLmFjY291bnRzLmRldiQ
ENV VITE_CLERK_PUBLISHABLE_KEY=$VITE_CLERK_PUBLISHABLE_KEY

COPY . .
RUN npm run build

FROM nginx:alpine
# nginx.conf is a template: at start the image fills in PORT and API_UPSTREAM (Railway sets PORT; set
# API_UPSTREAM to the backend's private address there). MARKETING_UPSTREAM, if set, routes the marketing pages.
ENV PORT=80 API_UPSTREAM=http://api:8000 NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY docker-entrypoint.d/25-marketing-routes.sh /docker-entrypoint.d/25-marketing-routes.sh
RUN sed -i 's/\r$//' /docker-entrypoint.d/25-marketing-routes.sh && chmod +x /docker-entrypoint.d/25-marketing-routes.sh
COPY --from=builder /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
