#ifndef STATE_BOUNDS_H
#define STATE_BOUNDS_H

#include "../states/state.h"

#include <optional>

enum class Consistency { YES, NO, UNKNOWN };

struct StateBounds {
    DBState lower;
    std::optional<DBState> upper_if_gap;
    Consistency consistent = Consistency::YES;
    DBState &upper() {
        return upper_if_gap ? *upper_if_gap : lower;
    }
    const DBState &upper() const {
        return upper_if_gap ? *upper_if_gap : lower;
    }
    bool has_gap() const {
      return upper_if_gap.has_value();
    }

    explicit StateBounds(DBState state) : lower(std::move(state)) {}
    StateBounds(DBState lower, DBState upper) :
        lower(std::move(lower)), upper_if_gap(std::move(upper)) {}
};

#endif //STATE_BOUNDS_H
