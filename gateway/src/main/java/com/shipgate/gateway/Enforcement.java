package com.shipgate.gateway;

/** What the channel is told to do. Anything but PROCEED means the action waits. */
public enum Enforcement {
    PROCEED,                 // ALLOW
    HELD_FOR_REVIEW,         // HOLD: a reviewer approves or releases it
    ESCALATED,               // ABSTAIN: the policy does not govern this action
    HELD_PENDING_DECISION;   // no decision in time: fail closed

    static Enforcement of(String decision) {
        return switch (decision) {
            case "ALLOW" -> PROCEED;
            case "HOLD" -> HELD_FOR_REVIEW;
            case "ABSTAIN" -> ESCALATED;
            default -> HELD_PENDING_DECISION;
        };
    }
}
