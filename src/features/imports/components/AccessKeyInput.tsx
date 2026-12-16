import { useRef, type ChangeEvent } from 'react';
import { Input } from '../../../components/ui/input';
import { Label } from '../../../components/ui/label';

type AccessKeyInputProps = {
  value: string;
  onChange: (value: string) => void;
  onBlur: () => void;
  inputRef: (element: HTMLInputElement | null) => void;
  error?: string;
  disabled?: boolean;
};

const ACCESS_KEY_LENGTH = 44;

/** Mantém só os dígitos da chave, no limite de 44. */
export function digitsFromAccessKey(value: string) {
  return value.replace(/\D/g, '').slice(0, ACCESS_KEY_LENGTH);
}

/** Exibe a chave em blocos de 4, como impressa na nota. */
export function formatAccessKey(value: string) {
  return digitsFromAccessKey(value).replace(/(\d{4})(?=\d)/g, '$1 ');
}

function caretAfterDigits(formatted: string, digitCount: number) {
  let position = 0;
  let seen = 0;
  while (position < formatted.length && seen < digitCount) {
    if (/\d/.test(formatted[position] ?? '')) seen += 1;
    position += 1;
  }
  return position;
}

export function AccessKeyInput({ value, onChange, onBlur, inputRef, error, disabled }: AccessKeyInputProps) {
  const inputElement = useRef<HTMLInputElement | null>(null);
  const digits = digitsFromAccessKey(value);
  const formatted = formatAccessKey(digits);

  const handleChange = (event: ChangeEvent<HTMLInputElement>) => {
    const raw = event.target.value;
    const cursor = event.target.selectionStart ?? raw.length;
    const digitsBeforeCursor = Math.min(
      raw.slice(0, cursor).replace(/\D/g, '').length,
      ACCESS_KEY_LENGTH,
    );
    const nextDigits = digitsFromAccessKey(raw);
    onChange(nextDigits);

    const nextFormatted = formatAccessKey(nextDigits);
    const nextCaret = caretAfterDigits(nextFormatted, Math.min(digitsBeforeCursor, nextDigits.length));
    requestAnimationFrame(() => {
      inputElement.current?.setSelectionRange(nextCaret, nextCaret);
    });
  };

  return (
    <div className="grid gap-2">
      <Label htmlFor="access_key">Chave de acesso</Label>
      <Input
        id="access_key"
        ref={(element) => {
          inputElement.current = element;
          inputRef(element);
        }}
        type="text"
        inputMode="numeric"
        autoComplete="off"
        spellCheck={false}
        placeholder="digite o código da nota"
        className="h-11 font-mono text-base tracking-wide"
        disabled={disabled}
        value={formatted}
        aria-invalid={!!error}
        aria-describedby={`access-key-progress${error ? ' access-key-error' : ''}`}
        onChange={handleChange}
        onBlur={onBlur}
      />
      <p id="access-key-progress" role="status" className="text-sm text-muted-foreground">
        {digits.length === ACCESS_KEY_LENGTH
          ? '44 de 44 dígitos. Confira a chave e clique em Avançar.'
          : `${digits.length} de 44 dígitos`}
      </p>
      {error && <p id="access-key-error" role="alert" className="text-sm text-destructive">{error}</p>}
    </div>
  );
}
