package com.shipgate.gateway;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import java.util.Map;

/**
 * A privileged action a channel wants to take: SIM change, port-out, device
 * order, eSIM transfer. The channel sends what it observed; it does not send a
 * verdict.
 */
public record ActionRequest(
        @NotNull Long sessionId,
        @NotNull Long accountId,
        @NotBlank String actionType,
        @NotNull Map<String, Object> evidence,
        Map<String, Object> order) {}
