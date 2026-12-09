# Modèle de formule Homebrew pour un tap `imraninho366/homebrew-tap` (généré par `video-kit package --homebrew`).
# Avant publication sur un tap, remplacer `url` et `sha256` par l'archive de la release GitHub correspondante :
#   bin/video-kit package --homebrew packaging/homebrew/video-kit.rb \
#     --url https://github.com/imraninho366/kit-montage-video/archive/refs/tags/v2.4.0.tar.gz \
#     --sha256 <SHA256_DE_L_ARCHIVE>
class VideoKit < Formula
  desc "Outillage local et réversible pour le montage vidéo avec Claude Code"
  homepage "https://github.com/imraninho366/kit-montage-video"
  url "https://github.com/imraninho366/kit-montage-video/archive/refs/tags/v2.4.0.tar.gz"
  sha256 "0000000000000000000000000000000000000000000000000000000000000000"
  version "2.4.0"

  depends_on "ffmpeg"
  depends_on "python@3.13"

  def install
    libexec.install "bin", "tools", "manifests", "skills", "third_party"
    (bin/"video-kit").write_env_script(
      libexec/"bin/video-kit",
      VIDEO_KIT_ROOT:   libexec,
      VIDEO_KIT_PYTHON: Formula["python@3.13"].opt_bin/"python3.13",
    )
  end

  test do
    assert_match "video-kit", shell_output("#{bin}/video-kit --version")
    assert_match "minimal", shell_output("#{bin}/video-kit profiles")
    system bin/"video-kit", "registry"
  end
end
