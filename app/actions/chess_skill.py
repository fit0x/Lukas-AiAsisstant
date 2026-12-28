# chess_skill.py — Lukas's chess: Stockfish for the thinking, the screen for the board.
#
# There is no chess screen in Lukas. He reads the board in the browser and either
# plays it (against a site's computer opponent) or says what the best move is (also
# on analysis and puzzle pages). Which page is in front is checked, so it is not
# used in a game against a person.

from __future__ import annotations

import io
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from core import emergency, outcome, pointer

ROOT = Path(__file__).resolve().parent.parent.parent
ENGINES = ROOT / "engines" / "stockfish"
THINK = 0.6                      # seconds per move: already far stronger than any person
IDLE_LIMIT = 300                 # seconds with nothing happening on the board
MODELS = ("gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.1-flash-lite")

COMPUTER_PAGES = ("chess.com/play/computer", "chess.com/game/computer")
STUDY_PAGES = ("chess.com/analysis", "chess.com/puzzles", "chess.com/lessons", "chess.com/practice",
               "lichess.org/analysis", "lichess.org/training", "lichess.org/study", "lichess.org/practice",
               "lichess.org/storm", "lichess.org/streak")
NOT_HERE = ("That page is not a computer game, analysis or puzzle page. In a game against a person Lukas "
            "does not move or suggest moves: it would be cheating the opponent.")

_lock = threading.Lock()
_job: dict = {}


class Lost(Exception):
    """The board cannot be followed any more; the text says why."""


# ── the engine ──────────────────────────────────────────────────────────────
def engine_path() -> Path | None:
    return next(iter(sorted(ENGINES.rglob("stockfish*.exe"))), None) if ENGINES.is_dir() else None


def open_engine():
    import chess.engine

    path = engine_path()
    if path is None:
        raise Lost(f"Stockfish is missing from {ENGINES}.")
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    engine = chess.engine.SimpleEngine.popen_uci(str(path), **flags)
    engine.configure({"Threads": 2, "Hash": 128})
    return engine


# ── the screen ──────────────────────────────────────────────────────────────
def page_kind() -> str:
    """'computer', 'study' or '' for whatever the browser in front is showing."""
    from core import screenact, screenview

    screenact.step_aside()
    view = screenview.look(budget_s=3.0, allow_ocr=False)
    url = ""
    for e in view.elements:
        if e.role in ("edit", "combobox") and re.search(r"address|url|العناوين|العنوان", e.name or "", re.I):
            url = (e.value or "").lower().strip()
            break
    host = re.sub(r"^https?://", "", url).removeprefix("www.")
    if host.startswith(COMPUTER_PAGES):
        return "computer"
    if host.startswith("lichess.org/") and any(re.search(r"Stockfish level \d", e.name or "") for e in view.elements):
        return "computer"               # usernames cannot contain spaces, so this is the site's engine
    return "study" if host.startswith(STUDY_PAGES) else ""


def grab():
    """(picture as an array, left, top) of the screen in use, at full size."""
    import mss
    import numpy as np

    from core.screenview import active_monitor

    with mss.mss() as sct:
        screen = active_monitor(sct)
        shot = sct.grab(screen)
    image = np.frombuffer(shot.bgra, np.uint8).reshape(shot.size[1], shot.size[0], 4)[:, :, 2::-1]
    return image.copy(), screen["left"], screen["top"]


def _ask(question: str, image):
    from PIL import Image

    from core import gemini

    picture = Image.fromarray(image)
    if picture.width > 1600:
        picture = picture.resize((1600, round(picture.height * 1600 / picture.width)))
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=85)
    content = [question, {"inline_data": {"mime_type": "image/jpeg", "data": out.getvalue()}}]
    for model in (*MODELS, gemini.FAST):
        answer = gemini.as_json(content, tier=model, timeout_ms=20000, default=None)
        if answer:
            return answer
    return None


def locate(image):
    """(left, top, size) of the chess board in the picture."""
    from core import chessboard

    box = chessboard.detect(image)
    if box is None:
        raise Lost("I can't see a chess board. It has to be a flat (2D) board, fully visible on the main screen")
    return box


def read_position(image, box, my_colour=None):
    """(board, white_bottom) for a game that may be half way through."""
    import chess

    from core import chessboard

    seen = chessboard.read(image, box)
    start = chessboard.bottom_is_white(seen)
    if start is not None:
        return chess.Board(), start
    left, top, size = (int(v) for v in box)
    crop = image[top:top + size, left:left + size]
    # Where the pieces are, and their colour, is measured; the model only has to name each one.
    cells = {f"r{i // 8 + 1}c{i % 8 + 1}": v for i, v in enumerate(seen) if v}
    listed = ", ".join(f"{k} ({'white' if v == chessboard.WHITE else 'black'})" for k, v in cells.items())
    wrong = ""
    for _ in range(3):
        answer = _ask("This picture is a chess board. rNcM means row N from the top, column M from the left. "
                      f"These squares hold pieces: {listed}. Name the piece on each. Reply with JSON only: "
                      '{"white_at_bottom": true|false, "pieces": {"r1c1": "K|Q|R|B|N|P", ...}}. '
                      "Use the coordinate letters, if shown, to decide which side is at the bottom." + wrong, crop)
        try:
            white_bottom = bool(answer["white_at_bottom"])
            board = chess.Board(None)
            for key, colour in cells.items():
                i = (int(key[1]) - 1) * 8 + int(key[3]) - 1
                kind = chess.Piece.from_symbol(str(answer["pieces"][key]).strip()[0].upper()).piece_type
                board.set_piece_at(chessboard.square_at(*divmod(i, 8), white_bottom),
                                   chess.Piece(kind, colour == chessboard.WHITE))
        except (TypeError, KeyError, ValueError, IndexError):
            continue
        me = my_colour if my_colour is not None else (chess.WHITE if white_bottom else chess.BLACK)
        board.turn = me
        board.set_castling_fen("KQkq")
        board.castling_rights = board.clean_castling_rights()
        kings = len(board.pieces(chess.KING, chess.WHITE)) == len(board.pieces(chess.KING, chess.BLACK)) == 1
        if kings and not board.pawns & chess.BB_BACKRANKS:
            return board, white_bottom
        wrong = " Your last answer was impossible (one king each, no pawns on the end rows); look again."
    raise Lost("I couldn't read the position reliably. Start a new game and I can follow it from the first move")


def _click(x: float, y: float) -> None:
    from core import screenact

    result = screenact.click(screenact.Point(round(x), round(y), origin="vision", label="chess"))
    if not result.ok:
        raise Lost(f"I couldn't click the board: {result.error}")


def _see(box):
    from core import chessboard

    image, _, _ = grab()
    return chessboard.read(image, box)


# ── playing ─────────────────────────────────────────────────────────────────
def follow(board, white_bottom, box, origin, engine, job, log) -> str:
    """Play the game on screen to its end. Returns how it ended."""
    import chess
    import chess.engine

    from core import chessboard

    me = chess.WHITE if white_bottom else chess.BLACK
    left, top, size = box
    pointer.esc_pressed()

    def centre(square):
        row, col = chessboard.cell_of(square, white_bottom)
        return origin[0] + left + (col + 0.5) * size / 8, origin[1] + top + (row + 0.5) * size / 8

    def result():
        if board.is_checkmate():
            return "Checkmate, I won." if board.turn != me else "Checkmate, I lost."
        return f"The game is drawn ({board.outcome(claim_draw=True).termination.name.lower().replace('_', ' ')})."

    def over():
        return board.is_game_over(claim_draw=False)

    idle_since, previous = time.time(), None
    while not job["stop"].is_set():
        if over():
            return result()
        if board.turn == me:
            if page_kind() != "computer":
                return "I stopped: the computer game is no longer on screen."
            move = engine.play(board, chess.engine.Limit(time=THINK)).move
            if pointer.esc_pressed():
                return "I stopped because you pressed Esc."
            if job["stop"].is_set():
                break
            name = board.san(move)
            _click(*centre(move.from_square))
            time.sleep(0.15)
            _click(*centre(move.to_square))
            if move.promotion:                              # the site asks which piece: queen sits on the square
                time.sleep(0.4)
                _click(*centre(move.to_square))
            board.push(move)
            job["moves"] += 1
            job["last"] = name
            log(f"Chess: I played {name}.")
            if over():
                return result()
            wanted, until = chessboard.expected(board, white_bottom), time.time() + 5
            while True:
                seen = _see(box)
                if seen == wanted:
                    break
                replies = chessboard.moves_to(board, seen, white_bottom)     # they may have answered already
                if replies:
                    break
                if time.time() > until:
                    board.pop()
                    raise Lost(f"my move {name} did not register on the board")
                time.sleep(0.25)
            idle_since, previous = time.time(), None
        else:
            seen = _see(box)
            if seen != chessboard.expected(board, white_bottom) and seen == previous:     # settled, not mid-animation
                found = chessboard.moves_to(board, seen, white_bottom)
                if found:
                    log(f"Chess: the computer played {board.san(found[0])}.")
                    board.push(found[0])
                    idle_since = time.time()
                elif time.time() - idle_since > 12:
                    raise Lost("I lost track of the board (something may be covering it)")
            previous = seen
            if time.time() - idle_since > IDLE_LIMIT:
                return "I stopped: nothing moved for a long time."
            job["stop"].wait(0.35)
    return "Stopped."


# ── coaching: he watches, the user moves ────────────────────────────────────
def coach(board, white_bottom, box, engine, job, advise, log) -> str:
    """Follow the board and give the best move on each of the user's turns. Touches nothing."""
    import chess
    import chess.engine

    from core import chessboard

    me = chess.WHITE if white_bottom else chess.BLACK
    advised, previous, odd_since, idle_since = None, None, None, time.time()
    pointer.esc_pressed()
    while not job["stop"].is_set():
        if pointer.esc_pressed():
            return "I stopped because you pressed Esc."
        if board.is_game_over(claim_draw=False):
            return f"The game is over: {board.result()}."
        if board.turn == me and advised != board.fen():
            if not page_kind():
                return "I stopped: that is no longer a computer game, analysis or puzzle page."
            move = engine.play(board, chess.engine.Limit(time=THINK)).move
            advised = board.fen()
            job["last"] = board.san(move)
            advise(board, move, white_bottom)
        seen = _see(box)
        if seen == chessboard.expected(board, white_bottom):
            odd_since = None
        elif seen == previous:                              # settled, not mid-animation
            found = chessboard.moves_to(board, seen, white_bottom)[:1] or chessboard.two_moves_to(board, seen, white_bottom)
            if found:
                for move in found:
                    log(f"Chess: {'you' if board.turn == me else 'they'} played {board.san(move)}.")
                    board.push(move)
                    job["moves"] += 1
                odd_since, idle_since = None, time.time()
            else:
                odd_since = odd_since or time.time()
                if time.time() - odd_since > 12:
                    raise Lost("I lost track of the board (something may be covering it). Ask me to coach again")
        previous = seen
        if time.time() - idle_since > IDLE_LIMIT * 2:
            return "I stopped: nothing moved for a long time."
        job["stop"].wait(0.35)
    return "Stopped."


def _play(job, player, coaching: bool = False) -> None:
    def log(text):
        if player:
            player.write_log(f"SYS: {text}")

    engine, end = None, "Stopped."
    try:
        time.sleep(1.0)
        kind = page_kind()
        if coaching and not kind:
            raise Lost("I coach on computer games, analysis and puzzle pages, not in a game against a person")
        if not coaching and kind != "computer":
            raise Lost("open a game against the computer first (chess.com Play Computer, or Lichess Play with the computer)")
        image, sx, sy = grab()
        box = locate(image)
        board, white_bottom = read_position(image, box)
        log(f"Chess: board found, I am {'White' if white_bottom else 'Black'}.")
        engine = open_engine()
        if coaching:
            def advise(board, move, white_bottom):
                words = describe(board, move)
                log(f"Chess: best move {words}.")
                if player and hasattr(player, "request_say"):
                    player.request_say(f"Tell the user, in one very short sentence in their language: the best move is {words}.")

            end = coach(board, white_bottom, box, engine, job, advise, log)
        else:
            end = follow(board, white_bottom, box, (sx, sy), engine, job, log)
    except Lost as e:
        end = f"I stopped: {e}."
    except Exception as e:
        end = f"I stopped because something went wrong: {e}"
        print(f"[Chess] {type(e).__name__}: {e}")
    finally:
        if engine:
            engine.quit()
        asked = job["stop"].is_set()
        job["stop"].set()
        log(f"Chess: {end}")
        if player and hasattr(player, "request_say") and not asked:
            player.request_say(f"Tell the user, in one short sentence in their language: {end}")


# ── advice ──────────────────────────────────────────────────────────────────
def describe(board, move) -> str:
    import chess

    piece = chess.piece_name(board.piece_type_at(move.from_square))
    words = f"{board.san(move)} ({piece} from {chess.square_name(move.from_square)} to {chess.square_name(move.to_square)})"
    return words


def best_move(fen: str, side: str) -> str:
    import chess
    import chess.engine

    colour = {"white": chess.WHITE, "black": chess.BLACK}.get(side)
    try:
        if fen:
            board = chess.Board(fen)
        else:
            if not page_kind():
                return outcome.failed("chess", NOT_HERE)
            image, _, _ = grab()
            board, _ = read_position(image, locate(image), colour)
        if colour is not None and not fen:
            board.turn = colour
        if not board.is_valid() and not board.king(board.turn):
            return outcome.failed("chess", "that is not a possible position")
        if board.is_game_over():
            return outcome.done("chess", result=f"the game is over: {board.result()}")
        engine = open_engine()
        try:
            info = engine.analyse(board, chess.engine.Limit(time=1.5))
        finally:
            engine.quit()
    except Lost as e:
        return outcome.failed("chess", str(e))
    except ValueError as e:
        return outcome.failed("chess", f"that position could not be read: {e}")
    line = info["pv"]
    value = info["score"].pov(board.turn)
    verdict = (f"mate in {value.mate()}" if value.is_mate() else f"{value.score() / 100:+.1f} pawns")
    after = board.variation_san(line[:6])
    return outcome.done("chess", result=f"Best move for {'White' if board.turn else 'Black'}: "
                        f"{describe(board, line[0])}. Evaluation {verdict}. Expected line: {after}",
                        note="Say the move and explain the idea briefly.")


# ── the tool ────────────────────────────────────────────────────────────────
def chess_tool(parameters: dict, player=None) -> str:
    global _job
    p = parameters or {}
    action = str(p.get("action", "best_move")).strip().lower()
    if action == "best_move":
        return best_move(str(p.get("fen", "")).strip(), str(p.get("side", "")).strip().lower())
    with _lock:
        running = _job if _job and not _job["stop"].is_set() else None
        if action == "stop":
            if running:
                running["stop"].set()
            return outcome.done("chess", result="stopped" if running else "no game was being played")
        if action == "status":
            return outcome.done("chess", result=f"playing, {running['moves']} moves, last {running['last']}"
                                if running else "not playing")
        if action not in ("play", "coach"):
            return outcome.failed("chess", f"unknown action '{action}'")
        if running:
            return outcome.done("chess", result="already on a game: say stop first")
        if engine_path() is None:
            return outcome.failed("chess", "Stockfish is not installed")
        _job = {"stop": threading.Event(), "moves": 0, "last": "-"}
        emergency.watch(_job["stop"])
        threading.Thread(target=_play, args=(_job, player, action == "coach"), daemon=True, name="chess").start()
    return outcome.started("chess", note="say only that you are on it")


TOOL = {
    "name": "chess",
    "description": (
        "Chess at full engine strength (Stockfish) on the board shown in the browser. action='play' plays the game "
        "on screen against the site's COMPUTER opponent (chess.com Play Computer, Lichess computer), move after move "
        "until it ends; action='coach' follows the board and tells the user the best move every turn while the USER "
        "makes the moves (computer, analysis and puzzle pages); action='best_move' says the best move for the position on screen (computer, analysis or "
        "puzzle page) or for a `fen`; 'stop' and 'status'. It refuses games against real people. "
        "Always use this for chess, never press_on_screen or keep_going."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "play | coach | best_move | stop | status"},
            "side": {"type": "STRING", "description": "white | black: whose move to find (best_move)"},
            "fen": {"type": "STRING", "description": "a position in FEN, if the user gives one"},
        },
        "required": ["action"],
    },
    "handler": chess_tool,
}
