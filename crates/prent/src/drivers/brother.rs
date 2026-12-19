//! Shared Brother raster primitives.

pub(super) fn packbits(data: &[u8], out: &mut Vec<u8>) {
    encode_runs(data, out, 3);
}

// Capture 02 encodes even isolated pairs as repeats, unlike QL.
pub(super) fn ptouch_packbits(data: &[u8], out: &mut Vec<u8>) {
    encode_runs(data, out, 2);
}

fn encode_runs(data: &[u8], out: &mut Vec<u8>, minimum: usize) {
    fn repeats(data: &[u8]) -> usize {
        data.iter()
            .take(128)
            .take_while(|&&byte| byte == data[0])
            .count()
    }
    let start = out.len();
    let mut i = 0;
    while i < data.len() {
        let count = repeats(&data[i..]);
        if count >= minimum {
            out.extend([(1_i16 - count as i16) as u8, data[i]]);
            i += count;
        } else {
            let first = i;
            i += 1;
            while i < data.len() && i - first < 128 && repeats(&data[i..]) < minimum {
                i += 1;
            }
            out.push((i - first - 1) as u8);
            out.extend_from_slice(&data[first..i]);
        }
    }
    if out.len() - start > data.len() {
        out.truncate(start);
        for literal in data.chunks(128) {
            out.push((literal.len() - 1) as u8);
            out.extend_from_slice(literal);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::packbits;

    #[test]
    fn packbits_round_trips_literal_limit_and_repeats() {
        for input in [
            (0..162).collect::<Vec<_>>(),
            vec![0x8b; 162],
            vec![1, 2, 2, 2, 3, 4, 4, 5],
        ] {
            let mut packed = Vec::new();
            packbits(&input, &mut packed);
            assert!(packed.len() <= input.len() + input.len().div_ceil(128));
            let mut decoded = Vec::new();
            let mut encoded = packed.as_slice();
            while let Some((&count, rest)) = encoded.split_first() {
                match count as i8 {
                    n @ 0..=127 => {
                        let (literal, tail) = rest.split_at(n as usize + 1);
                        decoded.extend(literal);
                        encoded = tail;
                    }
                    n @ -127..=-1 => {
                        decoded.extend(std::iter::repeat_n(rest[0], (1 - i16::from(n)) as usize));
                        encoded = &rest[1..];
                    }
                    _ => panic!("reserved PackBits count"),
                }
            }
            assert_eq!(decoded, input);
        }
    }
}
