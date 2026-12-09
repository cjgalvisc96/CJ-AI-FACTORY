FROM node:24-alpine AS build
WORKDIR /gui
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# Unprivileged nginx: listens on 8080 as uid 101 and renders its config from the template.
FROM nginxinc/nginx-unprivileged:1.29-alpine
ENV API_UPSTREAM=http://api.factory-system.svc.cluster.local:8080
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /gui/dist /usr/share/nginx/html
