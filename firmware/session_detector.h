#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace toilet_iot {

struct DetectorConfig {
  float occupied_cm = 40.0f;
  bool use_secondary_sensor = true;
  bool use_pir_sensor = false;
  bool require_pir_on_entry = false;
  uint32_t pir_entry_window_ms = 30000;
  uint32_t debounce_in_ms = 1000;
  uint32_t debounce_out_ms = 1000;
  uint32_t min_session_ms = 3000;
  uint32_t max_session_ms = 3600000;
  size_t max_consecutive_timeouts = 5;
};

struct CompletedSession {
  uint32_t start_ms = 0;
  uint32_t duration_s = 0;
  float confidence = 1.0f;
  bool truncated = false;
};

class MedianFilter5 {
 public:
  void reset() {
    count_ = 0;
    index_ = 0;
  }

  void push(float value) {
    window_[index_] = value;
    index_ = (index_ + 1) % window_.size();
    if (count_ < window_.size()) {
      ++count_;
    }
  }

  bool empty() const { return count_ == 0; }

  float median() const {
    if (count_ == 0) {
      return 0.0f;
    }
    std::array<float, 5> sorted = window_;
    std::sort(sorted.begin(), sorted.begin() + static_cast<std::ptrdiff_t>(count_));
    if (count_ % 2 == 1) {
      return sorted[count_ / 2];
    }
    return 0.5f * (sorted[(count_ / 2) - 1] + sorted[count_ / 2]);
  }

 private:
  std::array<float, 5> window_{};
  size_t count_ = 0;
  size_t index_ = 0;
};

enum class State : uint8_t {
  IDLE = 0,
  SEATED = 1,
  WAIT_CLEAR = 2,
};

struct StepResult {
  bool session_completed = false;
  CompletedSession session{};
  bool state_changed = false;
  State new_state = State::IDLE;
};

class SessionDetector {
 public:
  explicit SessionDetector(const DetectorConfig& cfg = DetectorConfig{}) : cfg_(cfg) {}

  State state() const { return state_; }
  bool ultrasonic_occupied() const { return ultrasonic_occupied_; }
  bool pir_entry_active(uint32_t now_ms) const {
    return has_pir_motion_ && (now_ms - last_pir_motion_ms_) <= cfg_.pir_entry_window_ms;
  }
  float filtered_distance_cm() const { return filter_.empty() ? -1.0f : filter_.median(); }

  StepResult update(
      uint32_t now_ms,
      float distance_cm,
      bool distance_valid,
      bool button_pressed,
      bool pir_motion = true) {
    StepResult result{};
    const bool valid_reading = distance_valid && std::isfinite(distance_cm) && distance_cm > 0.0f;

    if (valid_reading) {
      consecutive_timeouts_ = 0;
      filter_.push(distance_cm);
      ultrasonic_occupied_ = (filter_.median() < cfg_.occupied_cm);
    } else {
      ++consecutive_timeouts_;
      if (consecutive_timeouts_ >= cfg_.max_consecutive_timeouts) {
        ultrasonic_occupied_ = false;
      }
    }

    if (cfg_.use_pir_sensor && pir_motion) {
      has_pir_motion_ = true;
      last_pir_motion_ms_ = now_ms;
    }

    if (state_ == State::SEATED) {
      ++total_samples_;
      if (valid_reading) {
        ++valid_samples_;
      }
    }

    const bool seat_occupied = ultrasonic_occupied_ && (!cfg_.use_secondary_sensor || button_pressed);

    switch (state_) {
      case State::IDLE:
        handle_idle(now_ms, seat_occupied, valid_reading, result);
        break;
      case State::SEATED:
        handle_seated(now_ms, seat_occupied, result);
        break;
      case State::WAIT_CLEAR:
        handle_wait_clear(now_ms, seat_occupied, result);
        break;
    }

    return result;
  }

 private:
  DetectorConfig cfg_;
  MedianFilter5 filter_{};
  State state_ = State::IDLE;
  bool ultrasonic_occupied_ = false;
  size_t consecutive_timeouts_ = 0;

  bool has_pir_motion_ = false;
  uint32_t last_pir_motion_ms_ = 0;
  bool session_pir_confirmed_ = false;

  bool in_pending_ = false;
  uint32_t in_onset_ms_ = 0;
  bool out_pending_ = false;
  uint32_t out_onset_ms_ = 0;

  uint32_t session_start_ms_ = 0;
  uint32_t valid_samples_ = 0;
  uint32_t total_samples_ = 0;

  void handle_idle(uint32_t now_ms, bool seat_occupied, bool valid_reading, StepResult& result) {
    const bool pir_ok = !cfg_.use_pir_sensor || !cfg_.require_pir_on_entry || pir_entry_active(now_ms);
    if (!seat_occupied || !pir_ok) {
      in_pending_ = false;
      return;
    }
    if (!in_pending_) {
      in_pending_ = true;
      in_onset_ms_ = now_ms;
    }
    if ((now_ms - in_onset_ms_) >= cfg_.debounce_in_ms) {
      state_ = State::SEATED;
      session_start_ms_ = in_onset_ms_;
      session_pir_confirmed_ = (!cfg_.use_pir_sensor) || pir_entry_active(now_ms);
      in_pending_ = false;
      out_pending_ = false;
      total_samples_ = 1;
      valid_samples_ = valid_reading ? 1 : 0;
      result.state_changed = true;
      result.new_state = State::SEATED;
    }
  }

  void handle_seated(uint32_t now_ms, bool occupied, StepResult& result) {
    if (!occupied) {
      if (!out_pending_) {
        out_pending_ = true;
        out_onset_ms_ = now_ms;
      }
      if ((now_ms - out_onset_ms_) >= cfg_.debounce_out_ms) {
        const uint32_t duration_ms = out_onset_ms_ - session_start_ms_;
        if (duration_ms >= cfg_.min_session_ms) {
          result.session_completed = true;
          result.session.start_ms = session_start_ms_;
          result.session.duration_s = (duration_ms + 500U) / 1000U;
          result.session.confidence = compute_confidence();
          result.session.truncated = false;
        }
        state_ = State::IDLE;
        out_pending_ = false;
        result.state_changed = true;
        result.new_state = State::IDLE;
        return;
      }
    } else {
      out_pending_ = false;
    }

    if ((now_ms - session_start_ms_) >= cfg_.max_session_ms) {
      result.session_completed = true;
      result.session.start_ms = session_start_ms_;
      result.session.duration_s = cfg_.max_session_ms / 1000U;
      result.session.confidence = compute_confidence();
      result.session.truncated = true;
      state_ = State::WAIT_CLEAR;
      out_pending_ = false;
      result.state_changed = true;
      result.new_state = State::WAIT_CLEAR;
    }
  }

  void handle_wait_clear(uint32_t now_ms, bool occupied, StepResult& result) {
    if (occupied) {
      out_pending_ = false;
      return;
    }
    if (!out_pending_) {
      out_pending_ = true;
      out_onset_ms_ = now_ms;
    }
    if ((now_ms - out_onset_ms_) >= cfg_.debounce_out_ms) {
      state_ = State::IDLE;
      out_pending_ = false;
      result.state_changed = true;
      result.new_state = State::IDLE;
    }
  }

  float compute_confidence() const {
    float base = cfg_.use_secondary_sensor ? 1.0f : 0.65f;
    if (cfg_.use_pir_sensor && !session_pir_confirmed_) {
      base *= 0.85f;
    }
    const float ratio = (total_samples_ > 0)
                            ? static_cast<float>(valid_samples_) / static_cast<float>(total_samples_)
                            : 1.0f;
    float value = base * ratio;
    if (value < 0.10f) {
      value = 0.10f;
    } else if (value > 1.00f) {
      value = 1.00f;
    }
    return std::round(value * 100.0f) / 100.0f;
  }
};

template <size_t Capacity>
class SessionRingBuffer {
 public:
  bool empty() const { return count_ == 0; }
  bool full() const { return count_ == Capacity; }
  size_t size() const { return count_; }
  uint32_t dropped_count() const { return dropped_count_; }

  void push(const CompletedSession& session) {
    if (count_ == Capacity) {
      // Overwrite oldest unsent entry so newest sessions are preserved.
      head_ = (head_ + 1) % Capacity;
      --count_;
      ++dropped_count_;
    }
    const size_t tail = (head_ + count_) % Capacity;
    buffer_[tail] = session;
    ++count_;
  }

  const CompletedSession& peek() const { return buffer_[head_]; }

  void pop() {
    if (count_ == 0) {
      return;
    }
    head_ = (head_ + 1) % Capacity;
    --count_;
  }

 private:
  std::array<CompletedSession, Capacity> buffer_{};
  size_t head_ = 0;
  size_t count_ = 0;
  uint32_t dropped_count_ = 0;
};

}  // namespace toilet_iot
