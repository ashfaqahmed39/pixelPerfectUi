# HTTP/2 Deployment Requirement

`pixelperfectui.io` currently negotiates HTTP/1.1 at its public HTTPS endpoint. The frontend container cannot enable HTTP/2 because it serves plain HTTP on port 80 and TLS terminates before traffic reaches it.

Enable HTTP/2 at the public TLS reverse proxy or load balancer. For Nginx 1.25.1 or newer:

```nginx
server {
    listen 443 ssl;
    http2 on;
    server_name pixelperfectui.io;

    ssl_certificate /path/to/fullchain.pem;
    ssl_certificate_key /path/to/privkey.pem;

    location / {
        proxy_pass http://pixel-perfect-frontend:80;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
    }
}
```

If TLS terminates at a cloud load balancer or CDN, enable HTTP/2 in that service instead. Verify after deployment:

```bash
curl -sI --http2 https://pixelperfectui.io/ | sed -n '1p'
```

The first response line must contain `HTTP/2` rather than `HTTP/1.1`.
