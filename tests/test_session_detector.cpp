#include "session_detector.h"

#include <cassert>
#include <cmath>
#include <iostream>
#include <vector>

using namespace toilet_iot;

namespace {

DetectorConfig make_demo_config() {
  DetectorConfig cfg;
  cfg.occupied_cm = 40.0f;
  cfg.use_secondary_sensor = true;
  cfg.debounce_in_ms = 1000;
  cfg.debounce_out_ms = 1000;
  cfg.min_session_ms = 3000;
  cfg.max_session_ms = 60000;  // 60 s for quick truncation test
  cfg.max_consecutive_timeouts = 5;
  return cfg;
}

void test_normal_visit() {
  SessionDetector det(make_demo_config());
  std::vector<CompletedSession> events;

  for (uint32_t t = 0; t <= 10000; t += 200) {
    const bool seated = (t >= 1000 && t < 6000);
    const float dist = seated ? 25.0f : 120.0f;
    auto res = det.update(t, dist, true, seated);
    if (res.session_completed) {
      events.push_back(res.session);
    }
  }

  assert(events.size() == 1);
  assert(events[0].start_ms == 1000);
  assert(events[0].duration_s == 5);
  assert(!events[0].truncated);
  assert(std::fabs(events[0].confidence - 1.0f) < 0.01f);
}

void test_short_visit_discarded() {
  SessionDetector det(make_demo_config());
  std::vector<CompletedSession> events;

  // Seated for only 2.0 s (< 3.0 s min_session_ms)
  for (uint32_t t = 0; t <= 6000; t += 200) {
    const bool seated = (t >= 1000 && t < 3000);
    const float dist = seated ? 20.0f : 120.0f;
    auto res = det.update(t, dist, true, seated);
    if (res.session_completed) {
      events.push_back(res.session);
    }
  }

  assert(events.empty());
  assert(det.state() == State::IDLE);
}

void test_standing_near_without_button() {
  SessionDetector det(make_demo_config());
  std::vector<CompletedSession> events;

  // Distance is below 40 cm for 10 s, but button is never pressed.
  for (uint32_t t = 0; t <= 12000; t += 200) {
    auto res = det.update(t, 20.0f, true, false);
    assert(det.state() == State::IDLE);
    if (res.session_completed) {
      events.push_back(res.session);
    }
  }

  assert(events.empty());
}

void test_long_session_truncated() {
  SessionDetector det(make_demo_config());
  std::vector<CompletedSession> events;

  // Continuously seated for 70 s (> 60 s max_session_ms in test config)
  for (uint32_t t = 0; t <= 75000; t += 200) {
    const bool seated = (t >= 1000 && t <= 71000);
    const float dist = seated ? 25.0f : 120.0f;
    auto res = det.update(t, dist, true, seated);
    if (res.session_completed) {
      events.push_back(res.session);
    }
  }

  assert(events.size() == 1);
  assert(events[0].truncated);
  assert(events[0].duration_s == 60);
  assert(det.state() == State::IDLE);
}

void test_rapid_repeat_and_brief_glitch() {
  SessionDetector det(make_demo_config());
  std::vector<CompletedSession> events;

  // Visit 1: t=1000..6000 with a 400ms brief stand/glitch at t=3000 (< 1000ms debounce_out)
  // Gap: t=6000..8000 (2000ms >= 1000ms debounce_out)
  // Visit 2: t=8000..13000
  for (uint32_t t = 0; t <= 16000; t += 200) {
    bool seated = false;
    if (t >= 1000 && t < 6000) {
      seated = !(t >= 3000 && t < 3400);
    } else if (t >= 8000 && t < 13000) {
      seated = true;
    }
    const float dist = seated ? 25.0f : 120.0f;
    auto res = det.update(t, dist, true, seated);
    if (res.session_completed) {
      events.push_back(res.session);
    }
  }

  assert(events.size() == 2);
  assert(events[0].duration_s == 5);
  assert(events[1].duration_s == 5);
}

void test_median_filter_and_timeouts() {
  SessionDetector det(make_demo_config());
  std::vector<CompletedSession> events;

  // Establish seated state at t=1000..6000, inject 1 timeout and 1 high spike at t=3000, 3200
  for (uint32_t t = 0; t <= 9000; t += 200) {
    const bool seated = (t >= 1000 && t < 6000);
    float dist = seated ? 25.0f : 120.0f;
    bool valid = true;
    if (t == 3000) {
      valid = false;
      dist = 0.0f;
    } else if (t == 3200) {
      dist = 200.0f;  // single outlier rejected by median-of-5
    }
    auto res = det.update(t, dist, valid, seated);
    if (res.session_completed) {
      events.push_back(res.session);
    }
  }

  assert(events.size() == 1);
  assert(events[0].confidence < 1.0f);
  assert(events[0].confidence >= 0.90f);
}

void test_ring_buffer_wrap() {
  SessionRingBuffer<3> rb;
  for (uint32_t i = 1; i <= 4; ++i) {
    CompletedSession s{};
    s.start_ms = i * 1000;
    s.duration_s = i * 10;
    rb.push(s);
  }
  assert(rb.size() == 3);
  assert(rb.dropped_count() == 1);
  assert(rb.peek().duration_s == 20);
  rb.pop();
  assert(rb.peek().duration_s == 30);
  rb.pop();
  assert(rb.peek().duration_s == 40);
  rb.pop();
  assert(rb.empty());
}

}  // namespace

int main() {
  test_normal_visit();
  test_short_visit_discarded();
  test_standing_near_without_button();
  test_long_session_truncated();
  test_rapid_repeat_and_brief_glitch();
  test_median_filter_and_timeouts();
  test_ring_buffer_wrap();
  std::cout << "All 7 session_detector unit tests passed.\n";
  return 0;
}
