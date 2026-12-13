package me.projects.pushpage.service;

import me.projects.pushpage.model.User;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

/**
 * Default {@link QuotaPolicy} used when no cloud bean overrides it.
 * Self-hosted deployments publish without any daily limit.
 */
@Service
public class NoOpQuotaPolicy implements QuotaPolicy {

    @Value("${app.pinned.max-per-user:20}")
    private int pinnedMaxPerUser;

    @Override
    public void check(User user) {}

    @Override
    public Integer pinnedLimit(User user) {
        return user == null || user.admin() ? null : pinnedMaxPerUser;
    }
}
