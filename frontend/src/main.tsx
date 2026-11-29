import "./index.css"

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { MotionConfig } from "motion/react"
import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { RouterProvider } from "react-router"

import { router } from "@/app/router"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { ApiError } from "@/lib/api/client"
import { watchSystemTheme } from "@/lib/theme"

watchSystemTheme()

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: (count, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2,
    },
  },
})

const root = document.getElementById("root")
if (!root) throw new Error("#root missing from index.html")

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      {/* JS animations follow the system's "reduce motion" too (CSS ones do in index.css). */}
      <MotionConfig reducedMotion="user">
        <TooltipProvider delayDuration={250}>
          <RouterProvider router={router} />
          <Toaster />
        </TooltipProvider>
      </MotionConfig>
    </QueryClientProvider>
  </StrictMode>
)
