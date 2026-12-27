"""core/chessboard.py — read a 2D chess board from a picture of the screen.

Only three things are read for each square: empty, a white piece or a black
piece. That is enough to follow a game exactly, because python-chess knows which
legal move leads to what is now on the board, and it does not depend on any one
site's piece drawings.
"""
from __future__ import annotations

import chess
import numpy as np

EMPTY, WHITE, BLACK = 0, 1, 2

# screen order: row 0 is the top row, column 0 the left one
_ROWS, _COLS = np.divmod(np.arange(64), 8)
_LIGHT = ((_ROWS + _COLS) % 2) == 0          # top-left is a light square from either side


def _corners(image: np.ndarray, left: float, top: float, size: float) -> np.ndarray:
    """(64, 4, 3): a point just inside each corner of each square."""
    s = size / 8.0
    xs = left + (_COLS[:, None] + np.array([0.06, 0.94, 0.06, 0.94])) * s
    ys = top + (_ROWS[:, None] + np.array([0.06, 0.06, 0.94, 0.94])) * s
    xs = np.clip(xs.astype(np.int32), 0, image.shape[1] - 1)
    ys = np.clip(ys.astype(np.int32), 0, image.shape[0] - 1)
    return image[ys, xs].astype(np.float32)


def score(image: np.ndarray, left: float, top: float, size: float) -> float:
    """How much this square of the picture looks like a chequered board."""
    if left < 0 or top < 0 or left + size > image.shape[1] or top + size > image.shape[0]:
        return -1e9
    # corner medians ignore the odd coordinate letter or piece tip
    lum = np.median(_corners(image, left, top, size), axis=1) @ np.array([0.299, 0.587, 0.114], np.float32)
    light, dark = lum[_LIGHT], lum[~_LIGHT]
    spread = lambda v: float(np.median(np.abs(v - np.median(v))))
    value = float(np.median(light) - np.median(dark)) - 2.0 * (spread(light) + spread(dark))
    # A grid laid one square off still looks chequered in the middle, so count the squares that
    # do not fit: a whole row and column of them must cost more than a few highlighted squares.
    fitting = (np.sum(np.abs(light - np.median(light)) < 28) + np.sum(np.abs(dark - np.median(dark)) < 28)) / 64.0
    return value * float(fitting) ** 4 if value > 0 else value


def _corner_points(gray: np.ndarray, d: int = 3) -> np.ndarray:
    """(x, y) of places where four squares meet: diagonals alike, neighbours different."""
    a, b = gray[:-2 * d, :-2 * d], gray[:-2 * d, 2 * d:]
    c, e = gray[2 * d:, :-2 * d], gray[2 * d:, 2 * d:]
    ys, xs = np.nonzero((np.abs(a - e) < 12) & (np.abs(b - c) < 12) & (np.abs(a - b) > 28))
    if not len(xs):
        return np.zeros((0, 2))
    cells: dict = {}
    for x, y in zip(xs + d, ys + d):                        # pixels of one corner become one point
        for dx, dy in ((0, 0), (-1, 0), (0, -1), (-1, -1), (1, 0), (0, 1), (1, 1), (1, -1), (-1, 1)):
            near = cells.get((x // 7 + dx, y // 7 + dy))
            if near and abs(near[0] / near[2] - x) <= 5 and abs(near[1] / near[2] - y) <= 5:
                near[0] += x
                near[1] += y
                near[2] += 1
                break
        else:
            cells[(x // 7, y // 7)] = [float(x), float(y), 1]
        if len(cells) > 2500:
            break
    return np.array([(v[0] / v[2], v[1] / v[2]) for v in cells.values()])


def detect(image: np.ndarray) -> tuple | None:
    """(left, top, size) of the chess board in a picture of the screen, or None."""
    gray = (image.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)).astype(np.int16)
    pts = _corner_points(gray)
    if len(pts) < 9:
        return None
    # the usual distance to the next corner along a row is the width of a square
    order = pts[np.lexsort((pts[:, 0], pts[:, 1]))]
    gaps = np.zeros(400)
    for i, (x, y) in enumerate(order):
        row = order[(np.abs(order[:, 1] - y) <= 3) & (order[:, 0] > x + 29) & (order[:, 0] < x + 398)]
        if len(row):
            gaps[int(round(row[:, 0].min() - x))] += 1
    smooth = np.convolve(gaps, [1, 1, 1], mode="same")
    widths: list = []
    for g in np.argsort(smooth)[::-1]:
        if smooth[g] < 3 or len(widths) >= 6:
            break
        if all(abs(g - w) > 3 for w in widths):
            near = np.arange(max(0, g - 1), min(400, g + 2))
            widths.append(float((near * gaps[near]).sum() / max(1, gaps[near].sum())))
    best = (25.0, None)
    for width in widths:
        rel = (pts[None, :, :] - pts[:, None, :]) / width
        index = np.round(rel)
        fits = (np.abs(rel - index) * width < 5).all(axis=2) & (index >= 0).all(axis=2) & (index <= 6).all(axis=2)
        count = fits.sum(axis=1)
        for anchor in np.argsort(count)[::-1][:25]:         # a corner that could be the top-left inner one
            if count[anchor] < 9:
                break
            members = np.nonzero(fits[anchor])[0]
            steps = index[anchor, members]
            matrix = np.column_stack([np.ones(len(members)), steps[:, 0], steps[:, 1]])
            fx = np.linalg.lstsq(matrix, pts[members, 0], rcond=None)[0]
            fy = np.linalg.lstsq(matrix, pts[members, 1], rcond=None)[0]
            s = (fx[1] + fy[2]) / 2 if fx[1] > 0 and fy[2] > 0 else width
            for dx in (0, -1, 1):
                for dy in (0, -1, 1):
                    box = (fx[0] - s + dx * s, fy[0] - s + dy * s, 8 * s)
                    value = score(image, *box)
                    if value > best[0]:
                        best = (value, box)
    return None if best[1] is None else _snap(image, *best[1])


def _snap(image: np.ndarray, left: float, top: float, size: float) -> tuple:
    """Move the grid onto the colour changes between squares."""
    gray = image.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    s = size / 8.0
    slack = int(max(4, s * 0.14))

    def fit(profile: np.ndarray, start: float) -> tuple:
        best = (-1.0, start, size)
        for sz in np.arange(size - 2 * slack, size + 2 * slack + 0.1, 1.0):
            lines = np.arange(9) * sz / 8.0
            for x0 in np.arange(start - slack, start + slack + 0.1, 1.0):
                at = np.round(x0 + lines).astype(np.int32)
                if at[0] < 0 or at[-1] >= len(profile):
                    continue
                value = float(profile[at].sum())
                if value > best[0]:
                    best = (value, x0, sz)
        return best[1], best[2]

    def edges(block: np.ndarray, axis: int) -> np.ndarray:
        step = np.abs(np.diff(block, axis=axis)) > 18
        counts = step.sum(axis=1 - axis).astype(np.float32)
        return np.concatenate(([0.0], counts))          # index = first pixel of the new square

    y0, y1 = max(0, int(top)), min(image.shape[0], int(top + size))
    x0, x1 = max(0, int(left)), min(image.shape[1], int(left + size))
    nx, sx = fit(edges(gray[y0:y1, :], 1), left)
    ny, sy = fit(edges(gray[:, x0:x1], 0), top)
    return float(nx), float(ny), float((sx + sy) / 2)


def read(image: np.ndarray, box: tuple) -> list:
    """64 values in screen order: EMPTY, WHITE or BLACK."""
    left, top, size = box
    s = size / 8.0
    corners = _corners(image, left, top, size)
    out = []
    for i in range(64):
        row, col = divmod(i, 8)
        background = np.median(corners[i], axis=0)
        y0, y1 = int(top + (row + 0.16) * s), int(top + (row + 0.90) * s)
        x0, x1 = int(left + (col + 0.16) * s), int(left + (col + 0.84) * s)
        patch = image[y0:y1, x0:x1].astype(np.float32)
        ink = np.abs(patch - background).max(axis=2) > 28
        if ink.mean() < 0.09:
            out.append(EMPTY)
            continue
        lum = patch[ink] @ np.array([0.299, 0.587, 0.114], np.float32)
        # White pieces have a white body (a fifth of the square or more); black ones only thin highlights,
        # even the ones drawn with heavy outlines. Counting dark against light got white bishops wrong.
        out.append(WHITE if (lum > 215).sum() > 0.165 * ink.size else BLACK)
    return out


def square_at(row: int, col: int, white_bottom: bool) -> int:
    return chess.square(col, 7 - row) if white_bottom else chess.square(7 - col, row)


def cell_of(square: int, white_bottom: bool) -> tuple:
    """(row, col) on screen of a square."""
    f, r = chess.square_file(square), chess.square_rank(square)
    return (7 - r, f) if white_bottom else (r, 7 - f)


def expected(board: chess.Board, white_bottom: bool) -> list:
    out = []
    for i in range(64):
        piece = board.piece_at(square_at(*divmod(i, 8), white_bottom))
        out.append(EMPTY if piece is None else WHITE if piece.color == chess.WHITE else BLACK)
    return out


def bottom_is_white(seen: list) -> bool | None:
    """For a game at its starting position: which colour sits at the bottom. None if it is not the start."""
    empty_middle = all(v == EMPTY for v in seen[16:48])
    if empty_middle and all(v == WHITE for v in seen[48:]) and all(v == BLACK for v in seen[:16]):
        return True
    if empty_middle and all(v == BLACK for v in seen[48:]) and all(v == WHITE for v in seen[:16]):
        return False
    return None


def moves_to(board: chess.Board, seen: list, white_bottom: bool) -> list:
    """The legal moves after which the board would look like `seen` (queen promotions first)."""
    out = []
    for move in board.legal_moves:
        board.push(move)
        if expected(board, white_bottom) == seen:
            out.append(move)
        board.pop()
    out.sort(key=lambda m: 0 if m.promotion in (None, chess.QUEEN) else 1)
    return out


def two_moves_to(board: chess.Board, seen: list, white_bottom: bool) -> list:
    """A move and the reply to it, when both happened between two looks."""
    for move in list(board.legal_moves):
        board.push(move)
        replies = moves_to(board, seen, white_bottom)
        board.pop()
        if replies:
            return [move, replies[0]]
    return []
