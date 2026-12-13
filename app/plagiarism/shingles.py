import hashlib

from .config import MINHASH_PERMUTATIONS, SHINGLE_LENGTH, SUPER_SHINGLE_ROWS


def _hash(words):
    digest = hashlib.blake2b(' '.join(words).encode('utf-8'), digest_size=8).digest()
    return int.from_bytes(digest, 'big', signed=True)


def shingle_hash_sequence(tokens, k=SHINGLE_LENGTH):
    if k <= 0:
        raise ValueError('Длина шингла должна быть положительной')
    return tuple(_hash(tokens[i : i + k]) for i in range(len(tokens) - k + 1))


def shingle_hashes(tokens, k=SHINGLE_LENGTH):
    return set(shingle_hash_sequence(tokens, k))


def super_shingle_hashes(
    tokens,
    k=SHINGLE_LENGTH,
    rows_per_band=SUPER_SHINGLE_ROWS,
    permutations=MINHASH_PERMUTATIONS,
):
    if rows_per_band <= 0:
        raise ValueError('Число строк в полосе супершингла должно быть положительным')
    if permutations <= 0 or permutations % rows_per_band:
        raise ValueError('Число перестановок MinHash должно быть положительным и кратным числу строк в полосе')

    shingles = set(shingle_hash_sequence(tokens, k))
    if not shingles:
        return set()

    signature = []
    for permutation in range(permutations):
        key = permutation.to_bytes(8, 'big')
        signature.append(
            min(
                int.from_bytes(
                    hashlib.blake2b(
                        shingle.to_bytes(8, 'big', signed=True),
                        key=key,
                        digest_size=8,
                    ).digest(),
                    'big',
                )
                for shingle in shingles
            )
        )

    return {
        _hash(tuple(str(value) for value in signature[index : index + rows_per_band]))
        for index in range(0, permutations, rows_per_band)
    }
