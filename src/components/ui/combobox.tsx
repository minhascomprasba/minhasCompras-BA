import { Combobox as Primitive } from '@base-ui/react/combobox';
import { CaretDownIcon as ChevronDown, CheckIcon as Check } from '@phosphor-icons/react';
import { cn } from 'cn';

export function Combobox<Value>(props: Primitive.Root.Props<Value, false>) {
  return <Primitive.Root {...props} />;
}

export function ComboboxTrigger({ className, children, ...props }: Primitive.Trigger.Props) {
  return (
    <Primitive.Trigger
      data-slot="combobox-trigger"
      className={cn(
        'flex h-10 w-full min-w-0 items-center justify-between gap-2 rounded-lg border border-input bg-background px-3 text-left font-sans text-sm text-foreground outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50 [&_[data-slot=combobox-value]]:truncate',
        className
      )}
      {...props}
    >
      {children}
      <ChevronDown className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
    </Primitive.Trigger>
  );
}

export function ComboboxValue(props: Primitive.Value.Props) {
  return (
    <span data-slot="combobox-value" className="min-w-0 truncate">
      <Primitive.Value {...props} />
    </span>
  );
}

export function ComboboxInput({ className, ...props }: Primitive.Input.Props) {
  return (
    <Primitive.Input
      data-slot="combobox-input"
      className={cn(
        'h-9 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50',
        className
      )}
      {...props}
    />
  );
}

export function ComboboxContent({ className, ...props }: Primitive.Popup.Props) {
  return (
    <Primitive.Portal>
      <Primitive.Positioner sideOffset={4} align="start" className="z-50">
        <Primitive.Popup
          data-slot="combobox-content"
          className={cn(
            'app-shell-theme max-h-(--available-height) w-(--anchor-width) overflow-y-auto rounded-lg border border-border bg-popover p-1 text-popover-foreground shadow-lg outline-none',
            className
          )}
          {...props}
        />
      </Primitive.Positioner>
    </Primitive.Portal>
  );
}

export function ComboboxList({ className, ...props }: Primitive.List.Props) {
  return <Primitive.List data-slot="combobox-list" className={cn('max-h-64 overflow-y-auto', className)} {...props} />;
}

export function ComboboxItem({ className, children, ...props }: Primitive.Item.Props) {
  return (
    <Primitive.Item
      data-slot="combobox-item"
      className={cn(
        'relative flex cursor-default items-center rounded-md py-2 pr-8 pl-3 text-sm outline-none data-highlighted:bg-accent data-highlighted:text-accent-foreground',
        className
      )}
      {...props}
    >
      {children}
      <Primitive.ItemIndicator className="absolute right-2">
        <Check className="size-4" aria-hidden="true" />
      </Primitive.ItemIndicator>
    </Primitive.Item>
  );
}

export function ComboboxEmpty({ className, ...props }: Primitive.Empty.Props) {
  return <Primitive.Empty className={cn('p-3 text-sm text-muted-foreground empty:hidden', className)} {...props} />;
}