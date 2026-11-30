# The Vixana website as a container (for Coolify or any Docker host): Caddy serving the static files.
#   docker build -t vixana-website website && docker run -p 8080:80 vixana-website
FROM docker.io/library/caddy:2.10-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY . /srv
RUN rm -rf /srv/art /srv/Dockerfile /srv/Caddyfile /srv/README.md
