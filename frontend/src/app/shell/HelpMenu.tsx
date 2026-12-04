import { ArrowSquareOutIcon, FilmSlateIcon, KeyboardIcon, LifebuoyIcon, QuestionIcon } from "@phosphor-icons/react"

import { useState } from "react"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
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
  const [confirmStory, setConfirmStory] = useState(false)
  return (
    <>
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
          <DropdownMenuItem onSelect={() => setConfirmStory(true)}>
            <FilmSlateIcon /> Watch the story (3 min)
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
    <Dialog open={confirmStory} onOpenChange={setConfirmStory}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Play the story from the start?</DialogTitle>
          <DialogDescription>
            The story plays a fresh day so it runs the same way every time. The day you're in now ends, including what you changed.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="ghost" onClick={() => setConfirmStory(false)}>
            Keep my day
          </Button>
          <Button
            onClick={() => {
              setConfirmStory(false)
              startStory?.()
            }}
          >
            <FilmSlateIcon /> Play the story
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    </>
  )
}
