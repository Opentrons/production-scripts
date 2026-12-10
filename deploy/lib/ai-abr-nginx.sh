#!/usr/bin/env bash
# Shared nginx pieces for AI-ABR. Sourced by deploy/web.sh and deploy/staging so the
# /ai-abr/ proxy that staging tests is the one production uses.
# write_upgrade_map defines $connection_upgrade, which the /ai-abr/ block needs.
# write_ai_abr_locations requires AI_ABR_PORT to be set by the caller.

write_upgrade_map() {
    cat <<'EOF'
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}

EOF
}

write_ai_abr_locations() {
    cat <<EOF
    location = /ai-abr {
        return 301 /ai-abr/;
    }

    location /ai-abr/ {
        proxy_pass http://127.0.0.1:$AI_ABR_PORT/;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection \$connection_upgrade;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
        proxy_buffering off;
    }

EOF
}
