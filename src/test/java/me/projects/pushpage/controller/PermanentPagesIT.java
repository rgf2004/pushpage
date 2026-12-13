package me.projects.pushpage.controller;

import me.projects.pushpage.PostgresTestSupport;
import me.projects.pushpage.TestUsers;
import me.projects.pushpage.filter.ApiKeyAuthFilter;
import me.projects.pushpage.filter.RateLimitFilter;
import me.projects.pushpage.service.CleanupService;
import me.projects.pushpage.service.RateLimitService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.context.WebApplicationContext;
import tools.jackson.databind.ObjectMapper;

import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Timestamp;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

/** Permanent (pinned) pages: publish with permanent, PATCH to toggle, the per-user cap, cleanup. */
@SpringBootTest
@ActiveProfiles("test")
@TestPropertySource(properties = {"app.rate-limit.user-requests-per-minute=50", "app.pinned.max-per-user=2"})
class PermanentPagesIT extends PostgresTestSupport {

    static final String OWNER_KEY = "pp_perm-owner-key";
    static final String OTHER_KEY = "pp_perm-other-key";
    static final String ADMIN_KEY = "pp_perm-admin-key";
    static final ObjectMapper JSON = new ObjectMapper();

    @TempDir
    static Path tempDir;

    @DynamicPropertySource
    static void overrideProperties(DynamicPropertyRegistry registry) {
        registry.add("app.pages-dir", tempDir::toString);
    }

    @Autowired WebApplicationContext wac;
    @Autowired JdbcTemplate jdbc;
    @Autowired ApiKeyAuthFilter apiKeyAuthFilter;
    @Autowired RateLimitFilter rateLimitFilter;
    @Autowired RateLimitService rateLimitService;
    @Autowired CleanupService cleanupService;

    MockMvc mockMvc;

    @BeforeEach
    void setUp() {
        mockMvc = MockMvcBuilders.webAppContextSetup(wac).addFilters(apiKeyAuthFilter, rateLimitFilter).build();
        rateLimitService.clearBuckets();
        jdbc.execute("DELETE FROM pages");
        jdbc.execute("DELETE FROM users");
        TestUsers.insert(jdbc, "perm-owner", null, false, OWNER_KEY);
        TestUsers.insert(jdbc, "perm-other", null, false, OTHER_KEY);
        TestUsers.insert(jdbc, "perm-admin", null, true, ADMIN_KEY);
    }

    ResultActions publish(String key, boolean permanent) throws Exception {
        var req = post("/pages").contentType(MediaType.APPLICATION_JSON)
                .content(JSON.writeValueAsString(Map.of("html", "<p>x</p>", "title", "T", "permanent", permanent)));
        if (key != null) req = req.header("X-Api-Key", key);
        return mockMvc.perform(req);
    }

    String publishOk(String key, boolean permanent) throws Exception {
        String body = publish(key, permanent).andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
        return JSON.readTree(body).get("id").asString();
    }

    ResultActions setPermanent(String id, String key, Object permanent) throws Exception {
        var body = new java.util.HashMap<String, Object>();
        if (permanent != null) body.put("permanent", permanent);
        return mockMvc.perform(patch("/pages/" + id).contentType(MediaType.APPLICATION_JSON)
                .content(JSON.writeValueAsString(body)).header("X-Api-Key", key));
    }

    @Test
    void publishPermanent_hasNoExpiry_andSurvivesCleanup() throws Exception {
        publish(OWNER_KEY, true)
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.permanent").value(true))
                .andExpect(jsonPath("$.expires_at").doesNotExist());
        String id = jdbc.queryForObject("SELECT id FROM pages", String.class);
        jdbc.update("UPDATE pages SET created_at = ? WHERE id = ?",
                Timestamp.from(Instant.now().minus(400, ChronoUnit.DAYS)), id);

        cleanupService.runCleanup();

        assertThat(Files.exists(tempDir.resolve(id + ".html"))).isTrue();
        assertThat(jdbc.queryForObject("SELECT deleted_at FROM pages WHERE id = ?", Timestamp.class, id)).isNull();
    }

    @Test
    void publishNormal_isNotPermanent() throws Exception {
        publish(OWNER_KEY, false)
                .andExpect(jsonPath("$.permanent").value(false))
                .andExpect(jsonPath("$.expires_at").exists());
    }

    @Test
    void guestCannotPublishPermanent() throws Exception {
        publish(null, true).andExpect(status().isForbidden());
    }

    @Test
    void capIsEnforced_andCountedInMe() throws Exception {
        publishOk(OWNER_KEY, true);
        publishOk(OWNER_KEY, true);

        publish(OWNER_KEY, true).andExpect(status().isConflict());
        publish(OWNER_KEY, false).andExpect(status().isOk());

        mockMvc.perform(get("/me").header("X-Api-Key", OWNER_KEY))
                .andExpect(jsonPath("$.pinned_count").value(2))
                .andExpect(jsonPath("$.pinned_limit").value(2));
        mockMvc.perform(get("/me").header("X-Api-Key", ADMIN_KEY))
                .andExpect(jsonPath("$.pinned_limit").doesNotExist());
    }

    @Test
    void patch_pinsAndUnpins_unpinRestartsRetention() throws Exception {
        String id = publishOk(OWNER_KEY, false);

        setPermanent(id, OWNER_KEY, true).andExpect(status().isOk())
                .andExpect(jsonPath("$.permanent").value(true))
                .andExpect(jsonPath("$.expires_at").doesNotExist());
        assertThat(jdbc.queryForObject("SELECT expires_at FROM pages WHERE id = ?", Timestamp.class, id)).isNull();

        setPermanent(id, OWNER_KEY, false).andExpect(status().isOk())
                .andExpect(jsonPath("$.permanent").value(false))
                .andExpect(jsonPath("$.expires_at").exists());
        assertThat(jdbc.queryForObject("SELECT expires_at FROM pages WHERE id = ?", Timestamp.class, id).toInstant())
                .isAfter(Instant.now().plus(1, ChronoUnit.DAYS));
        assertThat(jdbc.queryForObject("SELECT pinned FROM pages WHERE id = ?", Boolean.class, id)).isFalse();
    }

    @Test
    void patch_atCap_returns409_butRepinningAPinnedPageIsFine() throws Exception {
        String a = publishOk(OWNER_KEY, true);
        publishOk(OWNER_KEY, true);
        String c = publishOk(OWNER_KEY, false);

        setPermanent(c, OWNER_KEY, true).andExpect(status().isConflict());
        setPermanent(a, OWNER_KEY, true).andExpect(status().isOk());
    }

    @Test
    void patch_requiresOwnership_andABody() throws Exception {
        String id = publishOk(OWNER_KEY, false);

        setPermanent(id, OTHER_KEY, true).andExpect(status().isForbidden());
        setPermanent(id, ADMIN_KEY, true).andExpect(status().isOk());
        setPermanent(id, OWNER_KEY, null).andExpect(status().isBadRequest());
        setPermanent("nope1234", OWNER_KEY, true).andExpect(status().isNotFound());
    }

    @Test
    void patch_onGuestPage_isForbidden() throws Exception {
        publish(null, false).andExpect(status().isOk());
        String id = jdbc.queryForObject("SELECT id FROM pages", String.class);

        setPermanent(id, OWNER_KEY, true).andExpect(status().isForbidden());
    }

    @Test
    void put_keepsAPinnedPagePinned_unlessToldOtherwise() throws Exception {
        String id = publishOk(OWNER_KEY, true);

        mockMvc.perform(put("/pages/" + id).contentType(MediaType.APPLICATION_JSON)
                        .content(JSON.writeValueAsString(Map.of("html", "<p>new</p>"))).header("X-Api-Key", OWNER_KEY))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.permanent").value(true))
                .andExpect(jsonPath("$.expires_at").doesNotExist());

        mockMvc.perform(put("/pages/" + id).contentType(MediaType.APPLICATION_JSON)
                        .content(JSON.writeValueAsString(Map.of("html", "<p>newer</p>", "permanent", false)))
                        .header("X-Api-Key", OWNER_KEY))
                .andExpect(jsonPath("$.permanent").value(false))
                .andExpect(jsonPath("$.expires_at").exists());
    }

    @Test
    void listPages_showsPermanentFlag() throws Exception {
        publishOk(OWNER_KEY, true);

        mockMvc.perform(get("/pages").header("X-Api-Key", OWNER_KEY))
                .andExpect(jsonPath("$[0].permanent").value(true))
                .andExpect(jsonPath("$[0].expires_at").doesNotExist());
    }
}
