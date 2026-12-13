# Ansible Role linuxfabrik.lfops.apache_httpd - Config Examples, Tips & Tricks

## HTTP/2

HTTP/2 is on by default, and `h2` is the preferred protocol on every connection that terminates TLS. Browsers negotiate HTTP/2 through ALPN during the TLS handshake and implement it over TLS only, so a vHost without a certificate keeps serving HTTP/1.1 with no further configuration needed.

The protocol is negotiated per connection, not per request chain. In the usual setup, a TLS-terminating reverse proxy in front of an application server, the browser talks HTTP/2 to the proxy and the proxy talks HTTP/1.1 to the backend, because `mod_proxy_http` speaks nothing else. The backend therefore needs neither a certificate nor HTTP/2 for the browser to get it.

Two things to keep in mind:

* HTTP/2 requires a threaded MPM. `mpm_event` is the default of this role and is the right choice; under `mpm_prefork`, `mod_http2` processes one request at a time per connection, which negates the point of the protocol.
* Several vHosts sharing one certificate (a wildcard, or several `subjectAltName` entries) let a browser reuse the same connection for all of them. Those vHosts must then carry an identical TLS configuration, otherwise Apache answers with `421 Misdirected Request`.

To offer HTTP/2 over cleartext as well, for a load balancer or `curl --http2` rather than a browser, add `h2c`:

```yaml
apache_httpd__mod_http2_protocols: 'h2 h2c http/1.1'
```

Verify the result from a client:

```bash
curl --http2 --head https://www.example.com/
```


## vHosts

### Minimal App vHost with PHP-FPM

A minimal working "app" vHost definition for a PHP-FPM application, located under http://test:
```yaml
apache_httpd__conf_server_admin: 'webmaster@example.com'
apache_httpd__mods__host_var:
  - filename: 'cgi'
    enabled: true
    state: 'present'
  - filename: 'proxy_fcgi'
    enabled: true
    state: 'present'
apache_httpd__vhosts__host_var:
  - template: 'app'
    virtualhost_port: 80
    conf_directory_index: 'index.php'
    conf_server_name: 'test'
```

### Reverse Proxy

```yaml
apache_httpd__mods__host_var:
  - filename: 'deflate'
    enabled: true
    state: 'present'
    template: 'deflate'
  - filename: 'proxy_http'
    enabled: true
    state: 'present'
    template: 'proxy_http'
  - filename: 'filter'
    enabled: true
    state: 'present'
    template: 'filter'
apache_httpd__vhosts__host_var:
  - template: 'proxy'
    allowed_http_methods:
      - 'GET'
      - 'HEAD'
      - 'OPTIONS'
      - 'POST'
      - 'PUT'
    conf_directory_index: 'index.php'
    conf_proxy_error_override: 'Off'
    conf_proxy_preserve_host: 'On'
    conf_server_name: 'www.example.com'
    raw: !unsafe |-
      # headers_module
      RequestHeader unset X-Forwarded-For
      RequestHeader unset X-Forwarded-Host
      RequestHeader unset X-Forwarded-Port
      RequestHeader set X-Forwarded-Proto "https"
      # ssl_module
      SSLEngine on
      SSLCertificateFile      /etc/pki/tls/certs/www.example.com.crt
      SSLCertificateKeyFile   /etc/pki/tls/private/www.example.com.key
      SSLCertificateChainFile /etc/pki/tls/certs/www.example.com-fullchain.crt
      # proxy_module and other
      <Proxy *>
          Require all granted
      </Proxy>
      # ProxyPass instead of `RewriteRule [proxy,last]`: the latter %-decodes
      # the URI pattern and forwards e.g. "?" unencoded to the backend, which
      # breaks WebDAV apps such as Nextcloud (file-not-found on rename).
      # See https://www.linuxfabrik.ch/blog/nextcloud-rewriterules-vs-proxypass.
      ProxyPass / http://webserver/
      ProxyPassReverse / http://webserver/
      ProxyPassReverse / http://www.example.com/
```

Remove the `X-Forwarded-*` headers that the client sends, on every vHost that forwards with `ProxyPass` or `RewriteRule ... [proxy]`. mod_proxy appends the client address to an `X-Forwarded-For` the client brought along, and the original host name to its `X-Forwarded-Host`, instead of replacing them, and passes a client's `X-Forwarded-Port` on unchanged. Applications that take the first entry, Keycloak for example, then use the client's value, so without the `RequestHeader` lines a client could choose the address the backend logs and checks, and the host name and port the backend builds its URLs from. A trusted proxy setting in the backend does not help, since the request does come from this Apache. mod_proxy sets `X-Forwarded-For` and `X-Forwarded-Host` again after the `RequestHeader` directives.

If a load balancer or CDN sits in front of this Apache, also list it in `apache_httpd__mod_remoteip_internal_proxy`. mod_remoteip then takes the client address from the load balancer's `X-Forwarded-For`, and mod_proxy passes exactly that address on. Without it, the backend sees the load balancer as the client.

### Redirect vHost

```yaml
apache_httpd__vhosts__host_var:
  - template: 'redirect'
    virtualhost_port: 80
    conf_server_name: 'www.example.com'
```


### WordPress vHost

The [wordpress](https://github.com/Linuxfabrik/lfops/tree/main/roles/wordpress) role injects this vHost by itself. Define it by hand only for a WordPress installation that is not managed by that role, and set `wordpress_url` to the site URL, otherwise the hotlink protection and the comment-spam rules have nothing to compare the referrer against:

```yaml
apache_httpd__mods__host_var:
  - filename: 'proxy_fcgi'
    enabled: true
    state: 'present'
apache_httpd__vhosts__host_var:
  - template: 'wordpress'
    virtualhost_port: 443
    allowed_http_methods:
      - 'GET'
      - 'HEAD'
      - 'OPTIONS'
      - 'POST'
    conf_allow_override: 'All'
    conf_directory_index: 'index.php'
    conf_document_root: '/var/www/html/blog.example.com'
    conf_options: 'FollowSymLinks'
    conf_server_name: 'blog.example.com'
    wordpress_url: 'https://blog.example.com'
```


### A non-hardened standard Apache vHost

This is an Apache configuration that is close to the RHEL default configuration, without any CIS remediations.

```yaml
apache_httpd__conf__host_var:
  - filename: 'expires'
    enabled: false
    state: 'present'
    template: 'expires'
  - filename: 'headers'
    enabled: false
    state: 'present'
    template: 'headers'
  - filename: 'mod_security'
    enabled: false
    state: 'present'
    template: 'mod_security'
apache_httpd__conf_add_default_charset: 'Off'
apache_httpd__conf_enable_send_file: 'Off'
apache_httpd__conf_limit_request_body: 1073741824
apache_httpd__conf_max_keep_alive_requests: 100
apache_httpd__conf_timeout: 60
apache_httpd__conf_trace_enable: 'On'
apache_httpd__mods__host_var:
  - filename: 'cgid'
    enabled: true
    state: 'present'
    template: 'cgid'
  - filename: 'deflate'
    enabled: true
    state: 'present'
    template: 'deflate'
  - filename: 'filter'
    enabled: true
    state: 'present'
    template: 'filter'
  - filename: 'proxy_http'
    enabled: true
    state: 'present'
    template: 'proxy_http'
  - filename: 'proxy_wstunnel'
    enabled: true
    state: 'present'
    template: 'proxy_wstunnel'
apache_httpd__vhosts__host_var:
  - template: 'proxy'
    virtualhost_port: 443
    skip_allowed_http_methods: true
    conf_proxy_timeout: 60
    conf_server_name: 'www.example.com'
    conf_timeout: 60
    raw: !unsafe |-
      RequestHeader set X-Forwarded-Proto "https"
      # ssl_module
      SSLEngine on
      SSLCertificateFile      /etc/pki/tls/certs/www.example.com.crt
      SSLCertificateKeyFile   /etc/pki/tls/private/www.example.com.key
      SSLCertificateChainFile /etc/pki/tls/certs/www.example.com-fullchain.crt
      # proxy_module and other
      <Proxy *>
          Require all granted
      </Proxy>
      # ProxyPass instead of `RewriteRule [proxy,last]`: the latter %-decodes
      # the URI pattern and forwards e.g. "?" unencoded to the backend, which
      # breaks WebDAV apps such as Nextcloud (file-not-found on rename).
      # See https://www.linuxfabrik.ch/blog/nextcloud-rewriterules-vs-proxypass.
      ProxyPass / http://webserver/
      ProxyPassReverse / http://webserver/
      ProxyPassReverse / http://www.example.com/
```


## `raw` Variable

A list of best practise Apache Configs and config snippets at your free disposal for the `raw` variable (which is inserted just before the closing `VirtualHost` directive). Unsorted. Use them as a starting point.

To implement a multiline `raw` statement, do this:

```yaml
raw: !unsafe |-
  # my config here...
```

To pass `{%Y-...` to `raw`-values, do this:
```yaml
raw: !unsafe |-
    LogFormat "%h %u [%{%Y-%m-%d %H:%M:%S}t.%{usec_frac}t] \"%r\" %>s %b" mylog
```



### mod_rewrite

Redirect from port 80 to port 443, including one exception:

```
RewriteCond %{SERVER_PORT} 80
RewriteCond %{REQUEST_URI} !^/\.well\-known/acme\-challenge/
RewriteRule ^(.*)$ https://%{HTTP_HOST}$1 [redirect=301,last]
```

Block IP addresses and ranges:

```
RewriteCond %{REMOTE_ADDR} ^10\.0\.0\.1 [OR]
RewriteCond %{REMOTE_ADDR} ^10\.32\.64\.250
RewriteRule ^ - [nocase,forbidden,last]
```

Block referrer links:

```
RewriteCond %{HTTP_REFERER} ^http(?:s)?://(?:.*)?\.(?:cc|eu|ru)(?:/.*)?$ [nocase,OR]
RewriteCond %{HTTP_REFERER} ^http(?:s)?://(?:.*\.)?(?:example1.com|example2.com)(?:/.*)?$ [nocase]
RewriteRule ^ - [nocase,forbidden,last]
```

Block requests with empty HTTP_USER_AGENT String:

```
RewriteCond %{HTTP_USER_AGENT} ^(?:\s|-)*$
RewriteRule ^ - [nocase,forbidden,last]
```

Block hotlinking to files:

```
RewriteCond %{HTTP_REFERER} !^$
RewriteCond %{HTTP_REFERER} !^http(?:s)?://(?:.*\.)?example\.net(?:/.*)?$ [nocase]
RewriteRule \.(?:jpe?g|gif|png|svg|webp|zip|rar|pdf)$ - [nocase,forbidden,last]
```


### HTTP Basic Authentication

CIS: You do not want to use this - it does not meet current security standards for protecting the login credentials and protecting the authenticated session.

```
<Location />
    AuthType Basic
    AuthName "Restricted Area"
    AuthBasicProvider file
    AuthUserFile /etc/httpd/.htpasswd
    Require user linuxfabrik-user
</Location>
```

Basic Auth for everything except one location:

```
<Location />
    AuthType Basic
    AuthName "Restricted Area"
    AuthBasicProvider file
    AuthUserFile /etc/httpd/.htpasswd
    Require expr %{REQUEST_URI} =~ m#^/except-this-url/.*#
    Require user linuxfabrik-user
</Location>
```


### Require directive examples

```
Require all denied
Require all granted

# complete subnet
Require ip 10.80

# a single IP
Require ip 192.168.109.7
Require local
Require user linuxfabrik-user
Require forward-dns host.example.com
```


### Security related HTTP headers

```
# Headers sorted by Category and Header Name
# https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers

# Caching
# https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cache-Control

# Caching: Maybe disable browser's cache validation due to cache poisoning attacks
#Header unset ETag

# The Cache-Control header is defined as part of HTTP/1.1 specifications and supersedes previous headers (e.g. Expires).
# The maximum amount of time a resource is considered fresh, relative to the time of the request.
# Caching: holds instructions for caching in both requests and responses
#Header set Cache-Control: "max-age=0, no-cache, no-store, must-revalidate"
# the .+ at the start of the regex ensures that files named ".png", or ".gif", for example, are not matched
<FilesMatch ".+\.(css|flv|gif|html?|ico|jpe?g|js|png|svg|swf|ttf|txt|woff2?)$">
   Header set Cache-Control "max-age=864000, public"
</FilesMatch>

# Security related Header: CSP allows to control resources the user agent is allowed to
# load for a given page (helps guard against cross-site scripting attacks). Always use
# "default-src 'none'", especially for APIs.
# https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Content-Security-Policy

# Sample Safe Policy - start using this:
Header set Content-Security-Policy: "\
    default-src 'none'; \
    base-uri 'none'; \
    block-all-mixed-content; \
    child-src 'none'; \
    connect-src 'none'; \
    font-src 'none'; \
    form-action 'none'; \
    frame-ancestors 'none'; \
    frame-src 'none'; \
    img-src 'none'; \
    manifest-src 'none'; \
    media-src 'none'; \
    object-src 'none'; \
    prefetch-src 'none'; \
    require-trusted-types-for 'script'; \
    sandbox; \
    script-src 'none'; \
    style-src 'none'; \
    worker-src 'none'; \
    "

# A Report-Only Policy (for Browser Console)
#Header set Content-Security-Policy-Report-Only: "\
#    default-src 'none'; \
#    base-uri 'none'; \
#    block-all-mixed-content; \
#    child-src 'none'; \
#    connect-src 'none'; \
#    font-src 'none'; \
#    form-action 'none'; \
#    frame-ancestors 'none'; \
#    frame-src 'none'; \
#    img-src 'none'; \
#    manifest-src 'none'; \
#    media-src 'none'; \
#    object-src 'none'; \
#    prefetch-src 'none'; \
#    require-trusted-types-for 'script'; \
#    sandbox; \
#    script-src 'none'; \
#    style-src 'none'; \
#    worker-src 'none'; \
#    "

# A real-life example for docs.linuxfabrik.ch
#Header set Content-Security-Policy: " \
#    default-src 'self'; \
#    base-uri 'none'; \
#    child-src 'none'; \
#    connect-src 'self' https://analytics.linuxfabrik.ch; \
#    font-src 'self' https://use.fontawesome.com; \
#    form-action 'self'; \
#    frame-ancestors 'none'; \
#    frame-src 'none'; \
#    img-src 'self' https://analytics.linuxfabrik.ch https://img.shields.io; \
#    manifest-src 'none'; \
#    media-src 'none'; \
#    object-src 'none'; \
#    prefetch-src 'none'; \
#    sandbox allow-same-origin allow-forms allow-scripts; \
#    script-src 'self' 'unsafe-eval' 'unsafe-inline' https://analytics.linuxfabrik.ch https://use.fontawesome.com; \
#    style-src 'self' 'unsafe-inline' https://use.fontawesome.com; \
#    worker-src 'none'; \
#    "
# Also set this if CSP directives uses any "unsafe" values.
#Header set X-XSS-Protection: "1; mode=block"

# https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Access-Control-Allow-Origin
# Security Header: indicates whether the response can be shared with requesting code from the given origin
Header set Access-Control-Allow-Origin "https://test.linuxfabrik.ch"
#  the response should also include a Vary response header with the value Origin — to indicate to browsers that server responses can differ based on the value of the Origin request header.
Header set Vary "Origin"

# Security Header: lets sites opt in to reporting and/or enforcement of Certificate Transparency requirements, to prevent the use of misissued certificates from going unnoticed
Header set Expect-CT: "max-age=86400, enforce"
# Security Header: allows a site to control which features and APIs can be used in the browser
Header set Permissions-Policy: "accelerometer=(), camera=(), geolocation=(), gyroscope=(), magnetometer=(), microphone=(), payment=(), usb=()"
# Security Header: controls how much referrer information (sent via the Referer header) should be included with requests
Header set Referrer-Policy: "strict-origin-when-cross-origin"
# Security Header: stops a browser from trying to MIME-sniff the content type and forces it to stick with the declared content-type
Header set X-Content-Type-Options: "nosniff"
# Security Header: tells the browser whether you want to allow your site to be framed or not. "frame-ancestors" in CSP is used instead.
#Header set X-Frame-Options: "SAMEORIGIN"
# Security Header: feature of Internet Explorer, Chrome and Safari that stops pages from loading when they detect reflected cross-site scripting (XSS) attacks
# Note: Most major browsers have dropped / deprecated support for this header in 2020.

# User-Agent Detection: Use for websites without Responsive Web Design, or
# where the addition of a DEFLATE filter depends on the User-Agent.
#Header append Vary: "User-Agent"

# Proxy: may also needs changes to the backend web application
RequestHeader set X-Forwarded-Proto "https"
```


### SSL/TLS settings

```
SSLEngine on
SSLCertificateFile      {{ __apache_httpd__openssl_certificate_path }}/localhost.pem
SSLCertificateKeyFile   {{ __apache_httpd__openssl_privatekey_path }}/localhost.key
SSLCertificateChainFile {{ __apache_httpd__openssl_chain_path }}/chain.pem
```


### mod_qos / Quality of Service

[mod_qos](http://mod-qos.sourceforge.net/index.html): If you decide to use HTTP/2, you should only use the request level control directives ("QS_Loc\*") as mod_qos works for the hypertext transfer protocol version 1.0 and 1.1 (RFC1945/RFC2616) only. If not using HTTP/2, you can use the full feature set of mod_qos, like this:

```
<IfModule qos_module>
    BrowserMatch "(curl|rclone|rsync|wget)" QS_Cond=tools

    # Defines the maximum allowed number of concurrent TCP connections for this virtual host.
    QS_SrvMaxConn                          100

    # Defines the maximum number of connections per source IP address for this virtual host.
    QS_SrvMaxConnPerIP                     1

    # Defines the number of concurrent requests for the specified request pattern (path and query).
    QS_LocRequestLimitMatch       "^.*$"   100

    # Only enforced for requests whose QS_Cond variable matches the specified condition:
    BrowserMatch "(curl|rclone|rsync|wget)" QS_Cond=tools
    QS_CondLocRequestLimitMatch   "^.*$"   1    tools

    # limits the download bandwidth when accessing MP4 files to 1 megabyte/sec
    # and does not allow more then 1 client to download such file type in
    # parallel:
    QS_LocKBytesPerSecLimitMatch \.mp4     1
    QS_LocRequestLimitMatch      \.mp4     1

    # Throttles the download bandwidth for the specified request pattern (path and query, in KBytes/sec).
    # If you want to throttle to 10 Mbit/sec (should be the default minimum), you have to provide "1250"
    # (multiply the data transfer rate value by 125).
    QS_LocKBytesPerSecLimitMatch  "^.*$"   1250
</IfModule>
```


### Proxy Passing Rules

BTW, using mod_rewrite is much more flexible than ProxyPass. This is an example of a reverse proxy passing incoming requests to a backend server.

```
# proxy_module and other
<Proxy *>
    Require all granted
</Proxy>
SSLProxyEngine On
SSLProxyCheckPeerCN Off
SSLProxyCheckPeerExpire On
RewriteRule ^/(.*) https://backend/$1 [proxy,last]
ProxyPassReverse / https://backend/
```

Load Balancing:

```yaml
apache_httpd__mods__host_var:
  - filename: 'lbmethod_byrequests'
    enabled: true
    state: 'present'
    template: 'lbmethod_byrequests'
  - filename: 'proxy_balancer'
    enabled: true
    state: 'present'
    template: 'proxy_balancer'
apache_httpd__vhosts__host_var:
  - template: 'proxy'
    raw: !unsafe |-
      <Proxy "balancer://mycluster">
          BalancerMember "http://srv10.example.com:80" route=1
          BalancerMember "http://srv11.example.com:80" route=2
          ProxySet lbmethod=byrequests
          ProxySet stickysession=ROUTEID
      </Proxy>
      RewriteRule      ^/(.*) balancer://mycluster/$1 [proxy,last]
      ProxyPassReverse / balancer://mycluster
```


### mod_maxminddb, GeoIP-Blocking

As a starting point. Have a look at https://docs.linuxfabrik.ch for details.

```
# GeoIP-Blocking
MaxMindDBEnable On
MaxMindDBFile COUNTRY_DB /usr/share/GeoIP/GeoLite2-Country.mmdb
MaxMindDBEnv MM_COUNTRY_CODE COUNTRY_DB/country/iso_code

# Deny all, but allow some specific countries, ordered alphabetically
SetEnvIf MM_COUNTRY_CODE AT AllowCountry
SetEnvIf MM_COUNTRY_CODE CH AllowCountry
SetEnvIf MM_COUNTRY_CODE DE AllowCountry
<Proxy *>
    <RequireAny>
        Require env AllowCountry
        # list of IP's in an external file, containing lines like
        # Require ip 10.1
        Include /etc/GeoIP-Whitelist.conf
    </RequireAny>
</Proxy>
```


### Limiting the Request Body on a Reverse Proxy

`LimitRequestBody` (`apache_httpd__conf_limit_request_body`) does not apply to requests that Apache forwards with mod_proxy: its input filter treats every proxy request as unlimited, whatever the global or `<Location>` value is. A check of the `Content-Length` header, for example with `<If>`, misses chunked requests, which have no `Content-Length`.

ModSecurity enforces its limit on forwarded requests as well, with and without `Content-Length`, and answers with `413`. Enable the module:

```yaml
apache_httpd__mods__host_var:
  - filename: 'security2'
    enabled: true
    state: 'present'
    template: 'security2'
```

Then add this to the `raw` content of the `proxy` vHost:

```
# security2_module
SecRuleEngine                 On
SecRequestBodyAccess          On
SecRequestBodyLimit           102400
SecRequestBodyNoFilesLimit    102400
```

* `SecRequestBodyLimit` caps every request body, file uploads included. ModSecurity's default is 128 MiB.
* `SecRequestBodyNoFilesLimit` caps the form fields of `application/x-www-form-urlencoded` and `multipart/form-data` requests. ModSecurity's default is 1 MiB. Set it to the same value or lower.
* With `SecRuleEngine DetectionOnly`, ModSecurity only logs a request above the limit and forwards it anyway.
* ModSecurity reads the complete request body before it forwards the request, in memory up to `SecRequestBodyInMemoryLimit` and in `SecTmpDir` beyond that. The backend therefore only sees an upload once it has fully arrived on the proxy.
* ModSecurity needs `mod_unique_id`, which the role enables by default. Without it, ModSecurity logs "ModSecurity requires mod_unique_id to be installed" and lets every request through unchecked.


### mod_security + OWASP CRS Rule Set

Will be installed on reverse proxy servers only.

As a starting point. Replace ``<MYVHOST>`` with your ``conf_server_name`` or FQDN.

```
<IfModule security2_module>

    LogFormat "%h %{GEOIP_COUNTRY_CODE}e %u [%{%Y-%m-%d %H:%M:%S}t.%{usec_frac}t] \"%r\" %>s %b \
    \"%{Referer}i\" \"%{User-Agent}i\" \"%{Content-Type}i\" %{remote}p %v %A %p %R \
    %{BALANCER_WORKER_ROUTE}e %X \"%{cookie}n\" %{UNIQUE_ID}e %{SSL_PROTOCOL}x %{SSL_CIPHER}x \
    %I %O %{ratio}n%% %D %{ModSecTimeIn}e %{ApplicationTime}e %{ModSecTimeOut}e \
    %{ModSecAnomalyScoreInPLs}e %{ModSecAnomalyScoreOutPLs}e \
    %{ModSecAnomalyScoreIn}e %{ModSecAnomalyScoreOut}e" extended

    LogFormat "[%{%Y-%m-%d %H:%M:%S}t.%{usec_frac}t] %{UNIQUE_ID}e %D \
    PerfModSecInbound: %{TX.perf_modsecinbound}M \
    PerfAppl: %{TX.perf_application}M \
    PerfModSecOutbound: %{TX.perf_modsecoutbound}M \
    TS-Phase1: %{TX.ModSecTimestamp1start}M-%{TX.ModSecTimestamp1end}M \
    TS-Phase2: %{TX.ModSecTimestamp2start}M-%{TX.ModSecTimestamp2end}M \
    TS-Phase3: %{TX.ModSecTimestamp3start}M-%{TX.ModSecTimestamp3end}M \
    TS-Phase4: %{TX.ModSecTimestamp4start}M-%{TX.ModSecTimestamp4end}M \
    TS-Phase5: %{TX.ModSecTimestamp5start}M-%{TX.ModSecTimestamp5end}M \
    Perf-Phase1: %{PERF_PHASE1}M \
    Perf-Phase2: %{PERF_PHASE2}M \
    Perf-Phase3: %{PERF_PHASE3}M \
    Perf-Phase4: %{PERF_PHASE4}M \
    Perf-Phase5: %{PERF_PHASE5}M \
    Perf-ReadingStorage: %{PERF_SREAD}M \
    Perf-WritingStorage: %{PERF_SWRITE}M \
    Perf-GarbageCollection: %{PERF_GC}M \
    Perf-ModSecLogging: %{PERF_LOGGING}M \
    Perf-ModSecCombined: %{PERF_COMBINED}M" perflog

    conf_error_logFormat "[%{cu}t] [%-m:%-l] %-a %-L %M"
    conf_log_level debug

    conf_error_log logs/modsec-<MYVHOST>-error.log
    conf_custom_log  logs/modsec-<MYVHOST>-access.log extended
    conf_custom_log  logs/modsec-<MYVHOST>-perf.log perflog env=write_perflog


    # == ModSec Base Configuration

    SecRuleEngine                 On

    SecRequestBodyAccess          On
    SecRequestBodyLimit           10000000
    SecRequestBodyNoFilesLimit    64000

    SecResponseBodyAccess         On
    SecResponseBodyLimit          10000000

    SecTmpDir                     /tmp/
    SecUploadDir                  /tmp/

    SecDebugLog                   logs/modsec-<MYVHOST>-debug.log
    SecDebugconf_log_level              0

    SecAuditEngine                RelevantOnly
    SecAuditLogRelevantStatus     "^(?:5|4(?!04))"
    SecAuditLogParts              ABEFHIJKZ

    SecAuditLogType               Concurrent
    SecAuditLog                   logs/modsec-<MYVHOST>-audit.log
    SecAuditLogStorageDir         logs/audit/

    SecDefaultAction              "phase:2,pass,log,tag:'Local Lab Service'"


    # == ModSec Rule ID Namespace Definition
    # Service-specific before Core Rule Set: 10000 -  49999
    # Service-specific after Core Rule Set:  50000 -  79999
    # Locally shared rules:                  80000 -  99999
    #  - Performance:                        90000 -  90199
    # Recommended ModSec Rules (few):       200000 - 200010
    # OWASP Core Rule Set:                  900000 - 999999


    # === ModSec timestamps at the start of each phase (ids: 90000 - 90009)

    SecAction "id:90000,phase:1,nolog,pass,setvar:TX.ModSecTimestamp1start=%{DURATION}"
    SecAction "id:90001,phase:2,nolog,pass,setvar:TX.ModSecTimestamp2start=%{DURATION}"
    SecAction "id:90002,phase:3,nolog,pass,setvar:TX.ModSecTimestamp3start=%{DURATION}"
    SecAction "id:90003,phase:4,nolog,pass,setvar:TX.ModSecTimestamp4start=%{DURATION}"
    SecAction "id:90004,phase:5,nolog,pass,setvar:TX.ModSecTimestamp5start=%{DURATION}"

    # SecRule REQUEST_FILENAME "@beginsWith /" \
    #    "id:90005,phase:5,t:none,nolog,noauditlog,pass,setenv:write_perflog"


    # === ModSec Recommended Rules (in modsec src package) (ids: 200000-200010)

    SecRule REQUEST_HEADERS:Content-Type "(?:application(?:/soap\+|/)|text/)xml" \
      "id:200000,phase:1,t:none,t:lowercase,pass,nolog,ctl:requestBodyProcessor=XML"

    SecRule REQUEST_HEADERS:Content-Type "application/json" \
      "id:200001,phase:1,t:none,t:lowercase,pass,nolog,ctl:requestBodyProcessor=JSON"

    SecRule REQBODY_ERROR "!@eq 0" \
      "id:200002,phase:2,t:none,deny,status:400,log,msg:'Failed to parse request body.',\
    logdata:'%{reqbody_error_msg}',severity:2"

    SecRule MULTIPART_STRICT_ERROR "!@eq 0" \
    "id:200003,phase:2,t:none,log,deny,status:403, \
    msg:'Multipart request body failed strict validation: \
    PE %{REQBODY_PROCESSOR_ERROR}, \
    BQ %{MULTIPART_BOUNDARY_QUOTED}, \
    BW %{MULTIPART_BOUNDARY_WHITESPACE}, \
    DB %{MULTIPART_DATA_BEFORE}, \
    DA %{MULTIPART_DATA_AFTER}, \
    HF %{MULTIPART_HEADER_FOLDING}, \
    LF %{MULTIPART_LF_LINE}, \
    SM %{MULTIPART_MISSING_SEMICOLON}, \
    IQ %{MULTIPART_INVALID_QUOTING}, \
    IP %{MULTIPART_INVALID_PART}, \
    IH %{MULTIPART_INVALID_HEADER_FOLDING}, \
    FL %{MULTIPART_FILE_LIMIT_EXCEEDED}'"

    SecRule TX:/^MSC_/ "!@streq 0" \
      "id:200005,phase:2,t:none,deny,status:500,\
      msg:'ModSecurity internal error flagged: %{MATCHED_VAR_NAME}'"


    # === ModSec Core Rule Set Base Configuration (ids: 900000-900999)

    Include    modsecurity.d/crs/crs-setup.conf

    SecAction "id:900110,phase:1,pass,nolog,\
      setvar:tx.inbound_anomaly_score_threshold=5,\
      setvar:tx.outbound_anomaly_score_threshold=4"

    SecAction "id:900000,phase:1,pass,nolog,\
      setvar:tx.paranoia_level=1"


    # === ModSec Core Rule Set: Runtime Exclusion Rules (ids: 10000-49999)

    # ...


    # === ModSecurity Core Rule Set Inclusion

    Include    modsecurity.d/crs/rules/*.conf


    # === ModSec Core Rule Set: Startup Time Rules Exclusions

    # Disables 403 status code after login into the application
    SecRuleRemoveById 920420


    # === ModSec timestamps at the end of each phase (ids: 90010 - 90019)

    SecAction "id:90010,phase:1,pass,nolog,setvar:TX.ModSecTimestamp1end=%{DURATION}"
    SecAction "id:90011,phase:2,pass,nolog,setvar:TX.ModSecTimestamp2end=%{DURATION}"
    SecAction "id:90012,phase:3,pass,nolog,setvar:TX.ModSecTimestamp3end=%{DURATION}"
    SecAction "id:90013,phase:4,pass,nolog,setvar:TX.ModSecTimestamp4end=%{DURATION}"
    SecAction "id:90014,phase:5,pass,nolog,setvar:TX.ModSecTimestamp5end=%{DURATION}"


    # === ModSec performance calculations and variable export (ids: 90100 - 90199)

    SecAction "id:90100,phase:5,pass,nolog,\
      setvar:TX.perf_modsecinbound=%{PERF_PHASE1},\
      setvar:TX.perf_modsecinbound=+%{PERF_PHASE2},\
      setvar:TX.perf_application=%{TX.ModSecTimestamp3start},\
      setvar:TX.perf_application=-%{TX.ModSecTimestamp2end},\
      setvar:TX.perf_modsecoutbound=%{PERF_PHASE3},\
      setvar:TX.perf_modsecoutbound=+%{PERF_PHASE4},\
      setenv:ModSecTimeIn=%{TX.perf_modsecinbound},\
      setenv:ApplicationTime=%{TX.perf_application},\
      setenv:ModSecTimeOut=%{TX.perf_modsecoutbound},\
      setenv:ModSecAnomalyScoreInPLs=%{tx.anomaly_score_pl1}-%{tx.anomaly_score_pl2}-%{tx.anomaly_score_pl3}-%{tx.anomaly_score_pl4},\
      setenv:ModSecAnomalyScoreOutPLs=%{tx.outbound_anomaly_score_pl1}-%{tx.outbound_anomaly_score_pl2}-%{tx.outbound_anomaly_score_pl3}-%{tx.outbound_anomaly_score_pl4},\
      setenv:ModSecAnomalyScoreIn=%{TX.anomaly_score},\
      setenv:ModSecAnomalyScoreOut=%{TX.outbound_anomaly_score}"
</IfModule>
```

### Matomo Realtime Tracking

In addition to the scheduled (batch) imports, access logs can be piped to Matomo in realtime. Configure the site in the [linuxfabrik.lfops.matomo_import_logs](https://github.com/Linuxfabrik/lfops/tree/main/roles/matomo_import_logs) role with `enabled: false`. This deploys the import script (`/usr/local/sbin/import_logs.py`) and the per-site auth file (`/etc/matomo-import-logs/<name>.conf`, mode `0600`, which keeps the `token_auth` out of the process list) while leaving the scheduled batch timer inactive, since the realtime piping below replaces it:

```yaml
matomo_import_logs__sites__host_var:
  - name: 'www.example.com'
    idsite: 1
    url: 'https://matomo.example.com'
    token_auth: 'linuxfabrik'
    # still required, as the (inactive) timer's service unit is rendered; not used by the realtime pipe.
    log_file: '/var/log/httpd/www.example.com-access.log-%Y%m%d'
    enabled: false
```

Then add the piped `CustomLog` to the vHost you want to track, via its `raw` variable. It sends the `combined` LogFormat, which the import script reads as `ncsa_extended`, and passes `--idsite`, since that format has no vHost name. The piped program runs as the user that started httpd (`root`), which can read the `0600` auth file. Using `raw` keeps the vHost's regular file access log (`conf_custom_log`) and adds the Matomo pipe as a second `CustomLog`; set `conf_custom_log` to the pipe instead if you want it to be the only access log.

```yaml
apache_httpd__vhosts__host_var:
  - template: 'proxy'
    conf_server_name: 'www.example.com'
    raw: !unsafe |-
      # Matomo realtime logging
      CustomLog "|/usr/local/sbin/import_logs.py \
      --debug --enable-http-errors --enable-http-redirects --enable-bots \
      --idsite=1 --url=https://matomo.example.com --output=/var/log/matomo.log --recorders=1 \
      --recorder-max-payload-size=1 --log-format-name=ncsa_extended \
      --auth-config=/etc/matomo-import-logs/www.example.com.conf \
      -" combined
```

### GELF Realtime Tracking

Pipe access logs to a Graylog GELF input via the vHost's `raw` variable. Define a `gelf` LogFormat that writes each request as a GELF JSON message, and the piped `CustomLog`:

```yaml
apache_httpd__vhosts__host_var:
  - template: 'proxy'
    conf_server_name: 'www.example.com'
    raw: !unsafe |-
      # GELF realtime logging
      LogFormat "{\n\
        \"version\": \"1.1\",\n\
        \"host\": \"%v\",\n\
        \"short_message\": \"%r\",\n\
        \"timestamp\": %{%s}t,\n\
        \"level\": 6,\n\
        \"_user_agent\": \"%{User-Agent}i\",\n\
        \"_remote_hostname\": \"%a\",\n\
        \"_duration_usec\": %D,\n\
        \"_http_status\": %>s,\n\
        \"_http_request_url\": \"%U\",\n\
        \"_http_query\": \"%q\",\n\
        \"_http_method\": \"%m\",\n\
        \"_http_version\": \"%H\",\n\
        \"_http_referer\": \"%{Referer}i\"\n\
      }" gelf
      CustomLog "|/usr/bin/nc --udp graylog.example.com 12201" gelf
```
