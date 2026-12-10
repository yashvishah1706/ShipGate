package com.shipgate.gateway;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import jakarta.validation.Valid;
import java.time.Duration;
import java.time.Instant;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.web.bind.annotation.*;

/**
 * The enforcement point. A channel calls this before it ships a device, moves a
 * number or swaps a SIM, and does what the response says.
 *
 * Three properties are the point of this class:
 *  - idempotent: the same Idempotency-Key never produces a second decision,
 *    so a channel retry cannot turn one action into two;
 *  - fail closed: if no decision arrives in time the action is held, not let
 *    through, because a missing answer is not an approval;
 *  - observable: every outcome and every fail-closed is counted.
 */
@RestController
@RequestMapping("/v1")
public class ActionController {
    private final KafkaTemplate<String, String> kafka;
    private final StringRedisTemplate redis;
    private final DecisionWaiter waiter;
    private final ObjectMapper json;
    private final MeterRegistry meters;
    private final Timer latency;
    private final Counter failClosed;
    private final Counter replays;

    @Value("${shipgate.topics.actions}") String actionsTopic;
    @Value("${shipgate.decision-timeout-ms}") long timeoutMs;
    @Value("${shipgate.idempotency-ttl-hours}") long ttlHours;

    public ActionController(KafkaTemplate<String, String> kafka, StringRedisTemplate redis,
                            DecisionWaiter waiter, ObjectMapper json, MeterRegistry meters) {
        this.kafka = kafka;
        this.redis = redis;
        this.waiter = waiter;
        this.json = json;
        this.meters = meters;
        this.latency = Timer.builder("shipgate.gateway.decision.latency")
                .description("time from request to decision, including the Kafka round trip")
                .register(meters);
        this.failClosed = Counter.builder("shipgate.gateway.fail.closed")
                .description("actions held because no decision arrived in time").register(meters);
        this.replays = Counter.builder("shipgate.gateway.idempotent.replays")
                .description("requests answered from a stored response").register(meters);
    }

    private String idemKey(String k) {
        return "sg:gw:idem:" + k;
    }

    @PostMapping("/actions")
    public ResponseEntity<JsonNode> submit(
            @RequestHeader(value = "Idempotency-Key", required = false) String key,
            @Valid @RequestBody ActionRequest req) throws Exception {
        if (key == null || key.isBlank()) {
            ObjectNode err = json.createObjectNode();
            err.put("error", "Idempotency-Key header is required for privileged actions");
            return ResponseEntity.badRequest().body(err);
        }
        String stored = redis.opsForValue().get(idemKey(key));
        if (stored != null) {
            replays.increment();
            ObjectNode prior = (ObjectNode) json.readTree(stored);
            prior.put("replayed", true);
            return ResponseEntity.status(statusFor(prior.path("enforcement").asText())).body(prior);
        }

        ObjectNode msg = json.createObjectNode();
        msg.put("idempotency_key", key);
        msg.put("session_id", req.sessionId());
        msg.put("account_id", req.accountId());
        msg.put("action_type", req.actionType());
        msg.put("requested_at", Instant.now().toString());
        msg.set("evidence", json.valueToTree(req.evidence()));
        if (req.order() != null) msg.set("order", json.valueToTree(req.order()));

        CompletableFuture<JsonNode> future = waiter.register(key);
        long t0 = System.nanoTime();
        kafka.send(actionsTopic, partitionKey(req), json.writeValueAsString(msg));

        ObjectNode out = json.createObjectNode();
        out.put("idempotency_key", key);
        out.put("session_id", req.sessionId());
        Enforcement e;
        try {
            JsonNode d = future.get(timeoutMs, TimeUnit.MILLISECONDS);
            latency.record(Duration.ofNanos(System.nanoTime() - t0));
            e = Enforcement.of(d.path("decision").asText());
            out.put("decision", d.path("decision").asText());
            out.set("fired", d.path("fired"));
            out.set("citations", d.path("citations"));
            out.put("threshold_source", d.path("threshold_source").asText(null));
            out.put("grounded", d.path("grounded").asBoolean(false));
        } catch (TimeoutException te) {
            waiter.forget(key);
            failClosed.increment();
            e = Enforcement.HELD_PENDING_DECISION;
            out.put("decision", "NONE");
            out.put("reason", "no decision within " + timeoutMs + " ms; held rather than allowed");
        }
        out.put("enforcement", e.name());
        meters.counter("shipgate.gateway.enforcement", "outcome", e.name()).increment();
        if (e != Enforcement.HELD_PENDING_DECISION) {
            // A fail-closed answer is not stored: the retry should get a real decision.
            redis.opsForValue().set(idemKey(key), json.writeValueAsString(out), Duration.ofHours(ttlHours));
        }
        return ResponseEntity.status(statusFor(e.name())).body(out);
    }

    /**
     * Orders to one destination share a partition so the decision service sees
     * them in event-time order; the address-velocity features are wrong otherwise.
     * Everything else is keyed by account.
     */
    static String partitionKey(ActionRequest req) {
        if (req.order() != null && req.order().get("ship_addr_id") != null) {
            return "addr:" + req.order().get("ship_addr_id");
        }
        return "acct:" + req.accountId();
    }

    static HttpStatus statusFor(String enforcement) {
        return "PROCEED".equals(enforcement) ? HttpStatus.OK : HttpStatus.ACCEPTED;
    }
}
