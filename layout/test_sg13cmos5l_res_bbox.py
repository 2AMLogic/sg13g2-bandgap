"""Check the SG13CMOS5L resistor helpers report their whole drawn footprint."""

import unittest

from common_sg13cmos5l import Builder, draw_rhigh, draw_rppd


class ResistorBboxTest(unittest.TestCase):
    def test_bbox_is_the_drawn_shapes_extent(self):
        # Straight, even and odd fold counts: end B changes rows with parity.
        for draw in (draw_rppd, draw_rhigh):
            for legs, length in ((1, 20.0), (2, 60.0), (3, 100.0), (16, 647.0)):
                with self.subTest(draw=draw.__name__, legs=legs):
                    b = Builder("res")
                    res = draw(b, "R", 2.0, length, 3.0, 5.0, "a", "b", legs=legs)
                    # Every layer, minus net labels and annotations.
                    boxes = [
                        shape.dbbox()
                        for index in b.layout.layer_indexes()
                        for shape in b.cell.shapes(index).each()
                        if not shape.is_text()
                    ]
                    drawn = (
                        min(box.left for box in boxes),
                        min(box.bottom for box in boxes),
                        max(box.right for box in boxes),
                        max(box.top for box in boxes),
                    )
                    for reported, actual in zip(res["bbox"], drawn):
                        self.assertAlmostEqual(reported, actual, places=3)


if __name__ == "__main__":
    unittest.main()
