import { useState } from "react";
import { Check, ChevronsUpDown, Search } from "lucide-react";
import * as Popover from "@radix-ui/react-popover";
import { Command } from "cmdk";
import { ColumnPreview } from "../../types/workspace";

export function TargetColumnPicker({
  columns,
  previews,
  selected,
  onSelect,
}: {
  columns: string[];
  previews: Record<string, ColumnPreview>;
  selected: string;
  onSelect: (col: string) => void;
}) {
  const [open, setOpen] = useState(false);

  const renderBadges = (preview?: ColumnPreview) => {
    if (!preview) return null;
    return preview.badges.map(b => (
      <span
        key={b}
        className={`ml-2 text-[10px] px-1.5 py-0.5 rounded-full border ${
          b === "recommended" ? "border-green-500/30 bg-green-500/10 text-green-400" :
          b === "suspicious" || b === "avoid" || b === "id-like" ? "border-red-500/30 bg-red-500/10 text-red-400" :
          b === "time-like" ? "border-blue-500/30 bg-blue-500/10 text-blue-400" :
          "border-white/10 bg-white/5 text-white/50"
        }`}
      >
        {b}
      </span>
    ));
  };

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          role="combobox"
          aria-expanded={open}
          className="flex w-full items-center justify-between rounded-2xl border border-white/10 bg-black/35 px-4 py-3 text-sm text-white outline-none transition hover:bg-white/[0.05]"
        >
          {selected || "Select target..."}
          <ChevronsUpDown className="ml-2 h-4 w-4 shrink-0 opacity-50" />
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content className="z-50 w-[var(--radix-popover-trigger-width)] rounded-2xl border border-white/10 bg-[#0a0a0c] shadow-2xl backdrop-blur-xl p-1" sideOffset={4}>
          <Command className="flex flex-col w-full h-full bg-transparent">
            <div className="flex items-center border-b border-white/10 px-3 py-2">
              <Search className="mr-2 h-4 w-4 shrink-0 opacity-50 text-white" />
              <Command.Input 
                placeholder="Search columns..." 
                className="flex-1 bg-transparent text-sm text-white outline-none placeholder:text-white/30"
              />
            </div>
            <Command.List className="max-h-[300px] overflow-y-auto p-1 overflow-x-hidden">
              <Command.Empty className="py-6 text-center text-sm text-white/50">No column found.</Command.Empty>
              <Command.Group>
                {columns.map((col) => {
                  const preview = previews[col];
                  return (
                    <Command.Item
                      key={col}
                      value={col}
                      onSelect={(currentValue) => {
                        onSelect(currentValue);
                        setOpen(false);
                      }}
                      className="relative flex cursor-pointer select-none items-center rounded-xl px-3 py-2 text-sm text-white/80 transition aria-selected:bg-white/10 aria-selected:text-white"
                    >
                      <Check
                        className={`mr-2 h-4 w-4 ${selected === col ? "opacity-100" : "opacity-0"}`}
                      />
                      <span className="truncate">{col}</span>
                      <div className="ml-auto flex items-center shrink-0">
                        {renderBadges(preview)}
                      </div>
                    </Command.Item>
                  );
                })}
              </Command.Group>
            </Command.List>
          </Command>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
