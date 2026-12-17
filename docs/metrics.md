# Metrics (Prometheus)

The publisher can expose Prometheus metrics (Micrometer) on a **separate management port**, `9090` by
default (`MANAGEMENT_PORT`). It is **off by default**: set `METRICS_ENABLED=true` to turn it on. With
the flag off, no extra port is opened.

- Path: `http://publisher:9090/actuator/prometheus`. Nothing else of Actuator is exposed.
- The port is **not** proxied by nginx and **not** published by `docker-compose.yml`, so it is
  reachable only from inside the compose network. It needs no authentication because of that: never
  proxy it or publish it on a public interface.
- To scrape it from another machine, publish it on a private address only, for example in a
  `docker-compose.override.yml`:

  ```yaml
  services:
    publisher:
      ports:
        - "192.168.x.y:9090:9090"   # a private interface, never 0.0.0.0 on a public host
  ```

## What you get

- The JVM, Tomcat, HikariCP and system metrics of Micrometer.
- `http_server_requests_seconds_{count,sum,bucket}` for every request, tagged `method`, `uri` (the
  route pattern, relative to `/api`, so low cardinality), `status` and `outcome`. Requests rejected by
  the rate limiter (`429`) are counted too.

Useful queries:

```promql
# sign-ups per 10 minutes (the endpoint answers 201)
sum(increase(http_server_requests_seconds_count{uri="/auth/signup",method="POST",status=~"2.."}[10m]))

# sign-ups blocked by the per-IP rate limit
sum(increase(http_server_requests_seconds_count{uri="/auth/signup",method="POST",status="429"}[10m]))
```

`/oauth/register` also creates rows and shares the sign-up limit; include it in an alert if you want
it covered. A `2xx` sign-up is not the same as a sent verification email (`EMAIL_ENABLED`): the email
can still be rate limited or fail.

Settings live at the end of `src/main/resources/application.properties` (`management.*`).
`src/test/resources/application.properties` replaces that file in tests, so `MetricsIT` repeats them:
keep both in sync.
