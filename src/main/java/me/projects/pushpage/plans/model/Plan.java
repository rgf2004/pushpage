package me.projects.pushpage.plans.model;

public enum Plan {
    tier1(30, 7, 5),
    tier2(100, 30, 20),
    tier3(500, 90, 100);

    public final int dailyLimit;
    public final int retentionDays;
    /** Max permanent (pinned) pages. */
    public final int pinnedLimit;

    Plan(int dailyLimit, int retentionDays, int pinnedLimit) {
        this.dailyLimit = dailyLimit;
        this.retentionDays = retentionDays;
        this.pinnedLimit = pinnedLimit;
    }
}
