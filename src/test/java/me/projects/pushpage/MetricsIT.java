package me.projects.pushpage;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

import java.net.ServerSocket;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * The Prometheus endpoint lives on the management port only, exposes nothing else, and records the
 * sign-up requests (docs/metrics.md: the signup alert is built on this series).
 */
// src/test/resources/application.properties replaces the main one, so the management settings from
// src/main/resources/application.properties are repeated here (keep them identical). Boot also
// switches metric export off in tests; the explicit per-registry flag wins over that default.
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT,
        properties = {
                "management.endpoints.access.default=none",
                "management.endpoint.prometheus.access=read-only",
                "management.endpoints.web.exposure.include=prometheus",
                "management.prometheus.metrics.export.enabled=true"})
class MetricsIT extends PostgresTestSupport {

    private static final int MANAGEMENT_PORT = freePort();

    @DynamicPropertySource
    static void managementPort(DynamicPropertyRegistry registry) {
        registry.add("management.server.port", () -> MANAGEMENT_PORT);
    }

    @Value("${local.server.port}")
    int port;

    private final HttpClient http = HttpClient.newHttpClient();

    @Test
    void signupRequestsAppearInPrometheusOutput() throws Exception {
        HttpResponse<String> signup = send("POST", "http://localhost:" + port + "/api/auth/signup",
                "{\"email\":\"metrics-it@example.com\",\"password\":\"password-123\"}");
        assertThat(signup.statusCode()).isBetween(200, 299);

        HttpResponse<String> scrape = send("GET", "http://localhost:" + MANAGEMENT_PORT + "/actuator/prometheus", null);
        assertThat(scrape.statusCode()).as(scrape.body()).isEqualTo(200);
        assertThat(scrape.body())
                .contains("http_server_requests_seconds_count")
                .containsPattern("uri=\"/auth/signup\"");
    }

    @Test
    void onlyPrometheusIsExposed() throws Exception {
        HttpResponse<String> env = send("GET", "http://localhost:" + MANAGEMENT_PORT + "/actuator/env", null);
        assertThat(env.statusCode()).as(env.body()).isEqualTo(404);
        HttpResponse<String> health = send("GET", "http://localhost:" + MANAGEMENT_PORT + "/actuator/health", null);
        assertThat(health.statusCode()).as(health.body()).isEqualTo(404);
    }

    @Test
    void mainPortDoesNotServeMetrics() throws Exception {
        assertThat(send("GET", "http://localhost:" + port + "/actuator/prometheus", null).statusCode()).isNotEqualTo(200);
        assertThat(send("GET", "http://localhost:" + port + "/api/actuator/prometheus", null).statusCode()).isNotEqualTo(200);
    }

    private HttpResponse<String> send(String method, String url, String json) throws Exception {
        HttpRequest.Builder b = HttpRequest.newBuilder(URI.create(url));
        if (json != null) {
            b.header("Content-Type", "application/json").method(method, HttpRequest.BodyPublishers.ofString(json));
        } else {
            b.method(method, HttpRequest.BodyPublishers.noBody());
        }
        return http.send(b.build(), HttpResponse.BodyHandlers.ofString());
    }

    private static int freePort() {
        try (ServerSocket s = new ServerSocket(0)) {
            return s.getLocalPort();
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }
}
