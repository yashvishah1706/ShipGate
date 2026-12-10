package com.shipgate.gateway;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.Properties;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import org.apache.kafka.clients.consumer.ConsumerConfig;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.ProducerConfig;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.apache.kafka.common.serialization.StringSerializer;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.http.*;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

/**
 * Runs against a real Kafka broker and a real Redis (no mocks, no embedded
 * fakes): KAFKA_BOOTSTRAP and SHIPGATE_REDIS_URL, defaulting to localhost.
 * A stub decider stands in for the Python decision service so the test checks
 * the gateway's own contract: idempotency, fail-closed, enforcement mapping.
 */
@org.springframework.boot.test.autoconfigure.actuate.observability.AutoConfigureObservability
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class GatewayIntegrationTest {
    static final String RUN = UUID.randomUUID().toString().substring(0, 8);
    static final String ACTIONS = "it-actions-" + RUN;
    static final String DECISIONS = "it-decisions-" + RUN;
    static final String BOOT = System.getenv().getOrDefault("KAFKA_BOOTSTRAP", "localhost:9092");

    @DynamicPropertySource
    static void props(DynamicPropertyRegistry r) {
        r.add("shipgate.topics.actions", () -> ACTIONS);
        r.add("shipgate.topics.decisions", () -> DECISIONS);
        r.add("shipgate.decision-timeout-ms", () -> "1500");
        r.add("spring.kafka.consumer.group-id", () -> "it-gw-" + RUN);
        r.add("spring.kafka.consumer.auto-offset-reset", () -> "earliest");
    }

    @Autowired TestRestTemplate http;
    final ObjectMapper json = new ObjectMapper();
    final AtomicBoolean running = new AtomicBoolean(true);
    final AtomicInteger seenByDecider = new AtomicInteger();
    Thread decider;

    @BeforeAll
    void startStubDecider() throws Exception {
        Properties c = new Properties();
        c.put(ConsumerConfig.BOOTSTRAP_SERVERS_CONFIG, BOOT);
        c.put(ConsumerConfig.GROUP_ID_CONFIG, "it-decider-" + RUN);
        c.put(ConsumerConfig.AUTO_OFFSET_RESET_CONFIG, "earliest");
        c.put(ConsumerConfig.KEY_DESERIALIZER_CLASS_CONFIG, StringDeserializer.class);
        c.put(ConsumerConfig.VALUE_DESERIALIZER_CLASS_CONFIG, StringDeserializer.class);
        Properties p = new Properties();
        p.put(ProducerConfig.BOOTSTRAP_SERVERS_CONFIG, BOOT);
        p.put(ProducerConfig.KEY_SERIALIZER_CLASS_CONFIG, StringSerializer.class);
        p.put(ProducerConfig.VALUE_SERIALIZER_CLASS_CONFIG, StringSerializer.class);
        decider = new Thread(() -> {
            try (var cons = new KafkaConsumer<String, String>(c); var prod = new KafkaProducer<String, String>(p)) {
                cons.subscribe(List.of(ACTIONS));
                while (running.get()) {
                    for (ConsumerRecord<String, String> rec : cons.poll(Duration.ofMillis(100))) {
                        seenByDecider.incrementAndGet();
                        JsonNode a = json.readTree(rec.value());
                        String type = a.path("action_type").asText();
                        if (type.equals("blackhole")) continue;      // never answered
                        ObjectNode d = json.createObjectNode();
                        d.put("idempotency_key", a.path("idempotency_key").asText());
                        d.put("session_id", a.path("session_id").asLong());
                        d.put("decision", type.equals("device_order") ? "HOLD" : "ALLOW");
                        d.putArray("fired").add(type.equals("device_order") ? "R_SHIP" : "");
                        d.putArray("citations");
                        d.put("threshold_source", "signed_register");
                        d.put("grounded", true);
                        prod.send(new ProducerRecord<>(DECISIONS, rec.key(), json.writeValueAsString(d)));
                    }
                }
            } catch (Exception e) {
                throw new RuntimeException(e);
            }
        });
        decider.start();
        Thread.sleep(3000);   // let both consumer groups join before the first request
    }

    @AfterAll
    void stop() throws Exception {
        running.set(false);
        decider.join(5000);
    }

    ResponseEntity<JsonNode> post(String key, String type, long sid) {
        HttpHeaders h = new HttpHeaders();
        h.setContentType(MediaType.APPLICATION_JSON);
        if (key != null) h.set("Idempotency-Key", key);
        Map<String, Object> body = Map.of("sessionId", sid, "accountId", 7L, "actionType", type,
                "evidence", Map.of("action_type", type));
        return http.exchange("/v1/actions", HttpMethod.POST, new HttpEntity<>(body, h), JsonNode.class);
    }

    @Test
    void missingIdempotencyKeyIsRejected() {
        assertThat(post(null, "sim_change", 1).getStatusCode()).isEqualTo(HttpStatus.BAD_REQUEST);
    }

    @Test
    void holdIsEnforcedAndARetryDoesNotDecideTwice() {
        String key = "k-hold-" + RUN;
        int before = seenByDecider.get();
        var first = post(key, "device_order", 101);
        assertThat(first.getStatusCode()).isEqualTo(HttpStatus.ACCEPTED);
        assertThat(first.getBody().path("enforcement").asText()).isEqualTo("HELD_FOR_REVIEW");
        var retry = post(key, "device_order", 101);
        assertThat(retry.getBody().path("replayed").asBoolean()).isTrue();
        assertThat(retry.getBody().path("enforcement").asText()).isEqualTo("HELD_FOR_REVIEW");
        assertThat(seenByDecider.get() - before).isEqualTo(1);
    }

    @Test
    void allowProceeds() {
        var r = post("k-allow-" + RUN, "sim_change", 102);
        assertThat(r.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(r.getBody().path("enforcement").asText()).isEqualTo("PROCEED");
    }

    @Test
    void noDecisionFailsClosedAndIsNotCached() {
        String key = "k-silent-" + RUN;
        var r = post(key, "blackhole", 103);
        assertThat(r.getStatusCode()).isEqualTo(HttpStatus.ACCEPTED);
        assertThat(r.getBody().path("enforcement").asText()).isEqualTo("HELD_PENDING_DECISION");
        var again = post(key, "blackhole", 103);
        assertThat(again.getBody().path("replayed").asBoolean(false)).isFalse();
    }

    @Test
    void prometheusEndpointExposesGatewayMetrics() {
        post("k-metrics-" + RUN, "sim_change", 104);
        String text = http.getForObject("/actuator/prometheus", String.class);
        assertThat(text).contains("shipgate_gateway_enforcement_total");
        assertThat(text).contains("shipgate_gateway_decision_latency_seconds");
    }
}
