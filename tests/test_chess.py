"""Lukas's chess: reading a drawn board, following a whole game, and staying off games against people."""
import importlib.util
import random
import sys
import threading
from pathlib import Path

import chess
import chess.svg
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
from PyQt6.QtCore import QByteArray, QRectF, Qt          # noqa: E402
from PyQt6.QtGui import QColor, QImage, QPainter          # noqa: E402
from PyQt6.QtSvg import QSvgRenderer                      # noqa: E402

from core import chessboard                               # noqa: E402

spec = importlib.util.spec_from_file_location("chess_skill_t", ROOT / "app" / "actions" / "chess_skill.py")
skill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(skill)

LICHESS = {"square light": "#f0d9b5", "square dark": "#b58863"}
CHESSCOM = {"square light": "#ebecd0", "square dark": "#779556", "square light lastmove": "#f5f682", "square dark lastmove": "#b9ca43"}


def screen(board, white_bottom=True, colours=LICHESS, box=(431, 157, 640), last=None):
    """A desktop-like picture with the board somewhere in it."""
    image = QImage(1600, 900, QImage.Format.Format_RGB888)
    image.fill(QColor("#262421"))
    p = QPainter(image)
    for i in range(14):                                     # panels, buttons and a move list around the board
        p.fillRect(1150, 80 + i * 45, 320, 30, QColor("#3c3a37" if i % 2 else "#ffffff"))
        p.fillRect(40, 80 + i * 55, 260, 36, QColor("#4a4845"))
    svg = chess.svg.board(board, coordinates=False, colors=colours, lastmove=last,
                          orientation=chess.WHITE if white_bottom else chess.BLACK)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(box[0], box[1], box[2], box[2]))
    p.end()
    ptr = image.constBits()
    ptr.setsize(image.sizeInBytes())
    return np.frombuffer(ptr, np.uint8).reshape(900, image.bytesPerLine() // 3, 3)[:, :1600].copy()


def random_positions(count, seed=7):
    rng = random.Random(seed)
    for n in range(count):
        board = chess.Board()
        for _ in range(rng.randint(0, 90)):
            if board.is_game_over():
                break
            board.push(rng.choice(list(board.legal_moves)))
        yield n, board


@pytest.mark.parametrize("colours", [LICHESS, CHESSCOM], ids=["lichess", "chesscom"])
def test_reads_drawn_boards(colours):
    rng = random.Random(3)
    for n, board in random_positions(14):
        white = n % 2 == 0
        box = (rng.randint(330, 500), rng.randint(60, 200), rng.choice([480, 563, 640, 702]))
        last = board.peek() if board.move_stack else None
        image = screen(board, white, colours, box, last)
        found = chessboard.detect(image)
        assert found and all(abs(a - b) <= 3 for a, b in zip(found, box)), (n, found, box)
        assert chessboard.read(image, found) == chessboard.expected(board, white), (n, board.fen())


def test_no_board_is_reported():
    plain = np.full((900, 1600, 3), 40, np.uint8)
    assert chessboard.detect(plain) is None


class Table:
    """A pretend chess site: it shows the board, takes clicks and answers with random moves."""

    def __init__(self, me, seed):
        self.board, self.white, self.picked = chess.Board(), me == chess.WHITE, None
        self.choosing = False
        self.rng, self.box = random.Random(seed), (431, 157, 640)
        if not self.white:
            self.reply()

    def reply(self):
        if not self.board.is_game_over():
            self.board.push(self.rng.choice(list(self.board.legal_moves)))

    def click(self, x, y):
        col, row = int((x - self.box[0]) // 80), int((y - self.box[1]) // 80)
        square = chessboard.square_at(row, col, self.white)
        if self.choosing:                                   # the "which piece?" popup takes this click
            self.choosing = False
            return
        if self.picked is None:
            self.picked = square
            return
        for move in self.board.legal_moves:
            if (move.from_square, move.to_square) == (self.picked, square) and move.promotion in (None, chess.QUEEN):
                self.board.push(move)
                self.picked = None
                self.choosing = move.promotion is not None
                self.reply()
                return
        self.picked = None                                  # a second click on the queen after promoting


@pytest.mark.parametrize("me,seed", [(chess.WHITE, 1), (chess.BLACK, 2)], ids=["white", "black"])
def test_plays_a_whole_game_by_looking(monkeypatch, me, seed):
    table = Table(me, seed)
    monkeypatch.setattr(skill, "THINK", 0.02)
    monkeypatch.setattr(skill, "page_kind", lambda: "computer")
    monkeypatch.setattr(skill, "_click", table.click)
    monkeypatch.setattr(skill.pointer, "esc_pressed", lambda: False)
    monkeypatch.setattr(skill, "_see", lambda box: chessboard.read(
        screen(table.board, table.white, CHESSCOM, table.box, table.board.peek() if table.board.move_stack else None), box))
    lines = []
    engine = skill.open_engine()
    try:
        job = {"stop": threading.Event(), "moves": 0, "last": "-"}
        end = skill.follow(chess.Board(), table.white, table.box, (0, 0), engine, job, lines.append)
    finally:
        engine.quit()
    assert end == "Checkmate, I won.", (end, table.board.fen(), lines[-6:])
    assert table.board.is_checkmate() and table.board.turn != me


def test_refuses_games_against_people(monkeypatch):
    from core import screenact, screenview

    def shows(url, *names):
        bar = screenview.Element(eid=1, role="edit", name="Address and search bar", value=url, left=0, top=0, width=1, height=1)
        rest = [screenview.Element(eid=i + 2, role="text", name=n, value="", left=0, top=0, width=1, height=1) for i, n in enumerate(names)]
        monkeypatch.setattr(screenview, "look", lambda **k: type("V", (), {"elements": [bar, *rest]})())
        return skill.page_kind()

    monkeypatch.setattr(screenact, "step_aside", lambda: False)
    assert shows("chess.com/play/computer") == "computer"
    assert shows("https://www.chess.com/game/computer/123") == "computer"
    assert shows("lichess.org/AbCd1234", "Stockfish level 8") == "computer"
    assert shows("lichess.org/AbCd1234", "Maria_92 (1500)") == ""
    assert shows("chess.com/game/live/987654") == ""
    assert shows("chess.com/play/online") == ""
    assert shows("evil.example/?x=chess.com/play/computer") == ""
    assert shows("lichess.org/analysis/standard/x") == "study"
    monkeypatch.setattr(skill, "page_kind", lambda: "")
    assert "cheating" in skill.best_move("", "")


def test_best_move_finds_a_mate():
    out = skill.best_move("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1", "")
    assert "Rd8#" in out and "mate in 1" in out


@pytest.mark.parametrize("me,seed", [(chess.WHITE, 5), (chess.BLACK, 6)], ids=["white", "black"])
def test_coach_follows_the_game_while_the_user_moves(monkeypatch, me, seed):
    table = Table(me, seed)
    monkeypatch.setattr(skill, "THINK", 0.02)
    monkeypatch.setattr(skill, "page_kind", lambda: "computer")
    monkeypatch.setattr(skill, "_click", lambda *a: pytest.fail("the coach must not click"))
    monkeypatch.setattr(skill.pointer, "esc_pressed", lambda: False)
    monkeypatch.setattr(skill, "_see", lambda box: chessboard.read(screen(table.board, table.white, LICHESS, table.box), box))
    advice = []

    def the_user_moves(board, move, white_bottom):
        assert board.fen().split()[0] == table.board.board_fen()           # the coach is up to date
        advice.append(move)
        table.board.push(move)
        table.reply()                                                     # the computer answers at once

    engine = skill.open_engine()
    try:
        job = {"stop": threading.Event(), "moves": 0, "last": "-"}
        end = skill.coach(chess.Board(), table.white, table.box, engine, job, the_user_moves, lambda t: None)
    finally:
        engine.quit()
    assert end == ("The game is over: 1-0." if me == chess.WHITE else "The game is over: 0-1."), (end, table.board.fen())
    assert len(advice) >= 3


def test_coach_stays_off_games_against_people(monkeypatch):
    monkeypatch.setattr(skill, "page_kind", lambda: "")
    monkeypatch.setattr(skill, "grab", lambda: pytest.fail("must not even read the board"))
    lines = []
    player = type("P", (), {"write_log": lambda s, t: lines.append(t)})()
    job = {"stop": threading.Event(), "moves": 0, "last": "-"}
    monkeypatch.setattr(skill.time, "sleep", lambda s: None)
    skill._play(job, player, coaching=True)
    assert "not in a game against a person" in lines[-1]
