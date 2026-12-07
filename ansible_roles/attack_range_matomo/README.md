# attack_range_matomo

Installs [Matomo](https://matomo.org) on Ubuntu 24.04 behind nginx and PHP-FPM, with MariaDB and a
Let's Encrypt certificate. Matomo is installed headless with the
[ExtraTools](https://github.com/Digitalist-Open-Cloud/Matomo-Plugin-ExtraTools) `matomo:install`
command, and the tracked website becomes Matomo's first site.

The role sets the `ar_outputs` fact, which Attack Range publishes as `${output.<server>.site_id}`
and `${output.<server>.url}` when the provisioning step lists `outputs: [site_id, url]`.

| Variable | Default | Meaning |
|---|---|---|
| `matomo_domain` | (required) | Public host name, e.g. `${server.matomo.publicIp}.sslip.io` |
| `matomo_site_url` | (required) | URL of the tracked website |
| `matomo_admin_password` | (required) | Password of the Matomo superuser and, by default, the database user |
| `matomo_admin_user` | `admin` | Superuser login |
| `matomo_site_name` | `Website` | Name of the tracked site |
| `matomo_version` | `latest` | Matomo release to download |
| `matomo_letsencrypt` | `true` | Request a certificate with certbot (port 80 must be reachable from the internet) |
| `matomo_letsencrypt_email` | `""` | Registration email; empty registers without one |
