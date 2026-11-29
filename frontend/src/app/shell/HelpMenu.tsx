import { ArrowSquareOutIcon, FilmSlateIcon, KeyboardIcon, LifebuoyIcon, QuestionIcon } from "@phosphor-icons/react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuShortcut,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { useHelp } from "@/lib/help"

/** Help: a guided tour of this seat, the whole story played back, shortcuts, and what this is. */
export function HelpMenu() {
  const startTour = useHelp((s) => s.startTour)
  const startStory = useHelp((s) => s.startStory)
  const setShortcuts = useHelp((s) => s.setShortcutsOpen)
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button size="icon-sm" variant="ghost" aria-label="Help">
          <QuestionIcon />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
        <DropdownMenuLabel className="text-2xs font-medium tracking-wide text-fg-3 uppercase">Help</DropdownMenuLabel>
        {startTour && (
          <DropdownMenuItem onSelect={() => startTour()}>
            <LifebuoyIcon /> Take the tour of this screen
          </DropdownMenuItem>
        )}
        {startStory && (
          <DropdownMenuItem onSelect={() => startStory()}>
            <FilmSlateIcon /> Watch the story (4 min)
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onSelect={() => setShortcuts(true)}>
          <KeyboardIcon /> Keyboard shortcuts
          <DropdownMenuShortcut>?</DropdownMenuShortcut>
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild>
          <a href="/" target="_blank" rel="noreferrer">
            <ArrowSquareOutIcon /> What is PartsPilot?
          </a>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
