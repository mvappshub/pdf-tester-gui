from __future__ import annotations
from pydantic import BaseModel, Field, model_validator, computed_field
from typing import List, Optional, Literal, Dict

Side = Literal["A", "B", "C", "D", "E", "F", "G", "H"]  # rozšířeno pro vícedisky

class Track(BaseModel):
    title: str = Field(min_length=1, description="Název tracku")
    side: Side = Field(description="Strana (A–H)")
    position: int = Field(ge=1, description="Pořadí na straně")
    length_seconds: int = Field(ge=0, description="Délka v sekundách")

    @computed_field
    @property
    def length(self) -> str:
        m, s = divmod(self.length_seconds, 60)
        return f"{m:02d}:{s:02d}"

class SideLengths(BaseModel):
    A: Optional[str] = None
    B: Optional[str] = None
    C: Optional[str] = None
    D: Optional[str] = None
    E: Optional[str] = None
    F: Optional[str] = None
    G: Optional[str] = None
    H: Optional[str] = None

class AlbumData(BaseModel):
    source_type: str = "pdf"
    source_path: str
    album_title: Optional[str] = None
    tracks: List[Track]
    side_lengths: SideLengths = Field(default_factory=SideLengths)
    needs_review: bool = False
    inference_notes: List[str] = Field(default_factory=list)
    source_sha256: Optional[str] = None

    @model_validator(mode="after")
    def _compute_and_validate(self) -> "AlbumData":
        totals: Dict[str, int] = {}
        by_side: Dict[str, List[int]] = {}
        for t in self.tracks:
            totals[t.side] = totals.get(t.side, 0) + t.length_seconds
            by_side.setdefault(t.side, []).append(t.position)

        # side lengths
        for side, total in totals.items():
            m, s = divmod(total, 60)
            setattr(self.side_lengths, side, f"{m:02d}:{s:02d}")

        # positions must be continuous 1..n per side
        for side, positions in by_side.items():
            if sorted(positions) != list(range(1, len(positions) + 1)):
                raise ValueError(
                    f"Positions on side {side} must be 1..n without gaps/dups."
                )

        # strip titles
        if self.album_title:
            self.album_title = self.album_title.strip()
        for t in self.tracks:
            t.title = t.title.strip()
        return self
