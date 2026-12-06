#!/bin/sh
# Route the public marketing pages (Astro) to MARKETING_UPSTREAM, e.g. http://marketing.railway.internal:4321,
# when this container is the site's public entry point (Railway). Without it, the file stays empty and the
# host nginx routes those pages instead (deploy/nginx/examplanner.in.conf). Keep the two lists in step.
set -eu

dir=/etc/nginx/marketing-routes
mkdir -p "$dir"
out="$dir/routes.conf"

if [ -z "${MARKETING_UPSTREAM:-}" ]; then
    : > "$out"
    exit 0
fi

up="${MARKETING_UPSTREAM%/}"
cat > "$out" <<EOF
location @marketing {
    set \$marketing_upstream $up;
    proxy_pass \$marketing_upstream;
    proxy_http_version 1.1;
    proxy_set_header Host \$host;
    proxy_set_header X-Real-IP \$remote_addr;
    proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto \$scheme;
}
location = /               { try_files /nonexistent @marketing; }
location = /about          { try_files /nonexistent @marketing; }
location = /contact        { try_files /nonexistent @marketing; }
location = /pricing        { try_files /nonexistent @marketing; }
location = /privacy        { try_files /nonexistent @marketing; }
location = /terms          { try_files /nonexistent @marketing; }
location = /refund-policy  { try_files /nonexistent @marketing; }
location = /404            { try_files /nonexistent @marketing; }
location ^~ /exams         { try_files /nonexistent @marketing; }
location ^~ /current-affairs { try_files /nonexistent @marketing; }
location ^~ /practice/     { try_files /nonexistent @marketing; }
location ^~ /_astro/       { try_files /nonexistent @marketing; }
location ~ ^/sitemap[a-z-]*\.xml\$ { try_files /nonexistent @marketing; }
location ~ ^/(robots\.txt|site\.webmanifest|og-image\.png|favicon\.ico|favicon-32\.png|apple-touch-icon\.png|icon-(192|512)\.png|logo-96\.webp)\$ {
    try_files /nonexistent @marketing;
}
EOF
echo "marketing pages -> $up"
