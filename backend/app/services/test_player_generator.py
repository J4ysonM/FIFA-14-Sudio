"""Testes unitários para o gerador procedural de jogadores."""

from __future__ import annotations

import unittest

from backend.app.services.player_generator import (
    LEVEL_PROFILES,
    generate_batch,
    generate_player,
)


class TestPlayerGenerator(unittest.TestCase):
    def test_faixas_por_nivel(self) -> None:
        for nivel, profile in LEVEL_PROFILES.items():
            ov_min, ov_max = profile["overall"]
            pot_min, pot_max = profile["potential"]
            age_min, age_max = profile["idade"]

            for seed in range(20):
                p = generate_player(nacionalidade=54, posicao=25, nivel=nivel, seed=seed)
                self.assertTrue(ov_min <= p["overallrating"] <= ov_max)
                self.assertTrue(pot_min <= p["potential"] <= pot_max)
                self.assertGreaterEqual(p["potential"], p["overallrating"])
                self.assertTrue(age_min <= p["idade"] <= age_max)
                self.assertIn(p["preferredfoot"], (1, 2))
                self.assertTrue(150 <= p["height"] <= 210)
                self.assertTrue(50 <= p["weight"] <= 120)

    def test_consistencia_goleiro_vs_atacante(self) -> None:
        gk = generate_player(nacionalidade=27, posicao=0, nivel="estrela", seed=42)
        st = generate_player(nacionalidade=54, posicao=25, nivel="estrela", seed=42)

        # Goleiro tem reflexos e elasticidade bem maiores que finalização
        self.assertGreater(gk["gkreflexes"], 75)
        self.assertGreater(gk["gkdiving"], 75)
        self.assertLess(gk["finishing"], 45)

        # Atacante tem finalização bem maior que reflexos de goleiro
        self.assertGreater(st["finishing"], 80)
        self.assertLess(st["gkreflexes"], 20)

    def test_distribuicao_batch(self) -> None:
        jogadores = generate_batch(
            quantidade=10,
            distribuicao={"promessa": 40, "rotacao": 40, "estrela": 20},
            seed=7,
        )
        self.assertEqual(len(jogadores), 10)
        niveis = [j["nivel"] for j in jogadores]
        self.assertEqual(niveis.count("promessa"), 4)
        self.assertEqual(niveis.count("rotacao"), 4)
        self.assertEqual(niveis.count("estrela"), 2)

    def test_nivel_invalido(self) -> None:
        with self.assertRaises(ValueError):
            generate_player(nacionalidade=54, posicao=25, nivel="lenda")


if __name__ == "__main__":
    unittest.main()
