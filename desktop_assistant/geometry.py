from PySide6.QtCore import QPoint, QRect


SNAP_DISTANCE = 14
SNAP_GAP = 8


def edge_values(rect):
    return {
        "left": rect.x(),
        "right": rect.x() + rect.width(),
        "top": rect.y(),
        "bottom": rect.y() + rect.height(),
    }


def nearest_candidate(current_value, candidates, snap_distance=SNAP_DISTANCE):
    best_value = current_value
    best_distance = snap_distance + 1

    for candidate in candidates:
        distance = abs(candidate - current_value)
        if distance <= snap_distance and distance < best_distance:
            best_value = candidate
            best_distance = distance

    return best_value


def snapped_position(position, size, neighbor_rects, screen_rect=None):
    moving_rect = QRect(position, size)
    moving_edges = edge_values(moving_rect)
    x_candidates = []
    y_candidates = []

    for rect in neighbor_rects:
        edges = edge_values(rect)

        x_candidates.extend(
            [
                edges["left"],
                edges["right"] - moving_rect.width(),
                edges["right"] + SNAP_GAP,
                edges["left"] - SNAP_GAP - moving_rect.width(),
            ]
        )
        y_candidates.extend(
            [
                edges["top"],
                edges["bottom"] - moving_rect.height(),
                edges["bottom"] + SNAP_GAP,
                edges["top"] - SNAP_GAP - moving_rect.height(),
            ]
        )

    if screen_rect:
        screen_edges = edge_values(screen_rect)
        x_candidates.extend(
            [
                screen_edges["left"],
                screen_edges["right"] - moving_rect.width(),
            ]
        )
        y_candidates.extend(
            [
                screen_edges["top"],
                screen_edges["bottom"] - moving_rect.height(),
            ]
        )

    snapped_x = nearest_candidate(moving_edges["left"], x_candidates)
    snapped_y = nearest_candidate(moving_edges["top"], y_candidates)
    return QPoint(snapped_x, snapped_y)


def resize_edge_candidates(neighbor_rects, screen_rect=None):
    x_candidates = []
    y_candidates = []

    for rect in neighbor_rects:
        edges = edge_values(rect)
        x_candidates.extend([edges["left"], edges["right"]])
        y_candidates.extend([edges["top"], edges["bottom"]])

    if screen_rect:
        edges = edge_values(screen_rect)
        x_candidates.extend([edges["left"], edges["right"]])
        y_candidates.extend([edges["top"], edges["bottom"]])

    return x_candidates, y_candidates


def snapped_resize_geometry(rect, resize_edges, min_width, min_height, neighbor_rects, screen_rect=None):
    x_candidates, y_candidates = resize_edge_candidates(neighbor_rects, screen_rect)
    left = rect.x()
    right = rect.x() + rect.width()
    top = rect.y()
    bottom = rect.y() + rect.height()

    if "left" in resize_edges:
        snapped_left = nearest_candidate(left, x_candidates)
        if right - snapped_left >= min_width:
            left = snapped_left

    if "right" in resize_edges:
        snapped_right = nearest_candidate(right, x_candidates)
        if snapped_right - left >= min_width:
            right = snapped_right

    if "top" in resize_edges:
        snapped_top = nearest_candidate(top, y_candidates)
        if bottom - snapped_top >= min_height:
            top = snapped_top

    if "bottom" in resize_edges:
        snapped_bottom = nearest_candidate(bottom, y_candidates)
        if snapped_bottom - top >= min_height:
            bottom = snapped_bottom

    return QRect(left, top, right - left, bottom - top)
