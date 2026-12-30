"""Tokenización BPE de paquetes Argos (formatos subword-nmt 0.1 y 0.2).

Las reglas del archivo son pares de símbolos en orden de prioridad. No se
entrena ningún modelo ni se requieren bibliotecas adicionales para BPE.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path


def archivo_tokenizador(carpeta: Path) -> Path | None:
    for nombre in ('sentencepiece.model', 'bpe.model'):
        archivo = carpeta / nombre
        if archivo.is_file() and not archivo.is_symlink() and archivo.stat().st_size:
            return archivo
    return None


class BPE:
    def __init__(self, archivo: Path):
        self.rangos = {}
        self.version = '0.1'
        with archivo.open(encoding='utf-8') as entrada:
            for linea in entrada:
                linea = linea.strip()
                if not linea:
                    continue
                if linea.startswith('#version:') and not self.rangos:
                    self.version = linea.split(':', 1)[1].strip()
                    if self.version not in ('0.1', '0.2'):
                        raise ValueError(f'versión BPE no compatible: {self.version}')
                    continue
                par = tuple(linea.split())
                if len(par) != 2:
                    raise ValueError('regla BPE inválida')
                self.rangos.setdefault(par, len(self.rangos))
        if not self.rangos:
            raise ValueError('modelo BPE vacío')

    @lru_cache(maxsize=8192)
    def segmenta(self, palabra: str) -> tuple[str, ...]:
        if not palabra:
            return ()
        simbolos = list(palabra)
        if self.version == '0.2':
            simbolos[-1] += '</w>'
        else:
            simbolos.append('</w>')
        while len(simbolos) > 1:
            candidatos = set(zip(simbolos, simbolos[1:])) & self.rangos.keys()
            if not candidatos:
                break
            par = min(candidatos, key=self.rangos.__getitem__)
            unidos = []
            i = 0
            while i < len(simbolos):
                if i + 1 < len(simbolos) and (simbolos[i], simbolos[i + 1]) == par:
                    unidos.append(''.join(par))
                    i += 2
                else:
                    unidos.append(simbolos[i])
                    i += 1
            simbolos = unidos
        if simbolos[-1] == '</w>':
            simbolos.pop()
        elif simbolos[-1].endswith('</w>'):
            simbolos[-1] = simbolos[-1][:-4]
        return tuple(s + '@@' if i < len(simbolos) - 1 else s for i, s in enumerate(simbolos))

    def encode(self, palabras: list[str]) -> list[str]:
        return [segmento for palabra in palabras for segmento in self.segmenta(palabra)]

    @staticmethod
    def decode(segmentos: list[str]) -> list[str]:
        return ' '.join(segmentos).replace('@@ ', '').split()
