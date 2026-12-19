# Quarto starts R in website/ (the Quarto project), so the repo-root
# .Rprofile that activates renv never runs during a render. Activate the
# repo-root renv library here so renders use the locked packages.
local({
    root <- normalizePath("..")
    Sys.setenv(RENV_PROJECT = root)
    owd <- setwd(root)
    on.exit(setwd(owd))
    source(file.path(root, "renv", "activate.R"))
})
