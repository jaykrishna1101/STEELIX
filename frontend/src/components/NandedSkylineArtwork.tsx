import React from 'react'

export interface NandedSkylineArtworkProps {
  className?: string
  variant?: 'wide' | 'compact'
}

/**
 * Etched heritage illustration inspired by Nanded civic landmarks
 * (Kandhar/Nanded fort bastion, riverfront ghat & Hazur Sahib dome).
 * Rendered inline as crisp vector line-art with aria-hidden.
 */
export const NandedSkylineArtwork: React.FC<NandedSkylineArtworkProps> = ({
  className = '',
  variant = 'wide',
}) => {
  if (variant === 'compact') {
    return (
      <svg
        viewBox="0 0 240 64"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className={`text-[#4A3F35] ${className}`}
        aria-hidden="true"
        focusable="false"
      >
        <path d="M4 54H236" stroke="currentColor" strokeWidth="1.2" />
        <path
          d="M22 54V36H34V31H38V36H48V31H52V36H62V54M34 54V43C34 40 42 40 42 43V54M72 54V38H102V54M114 54V34H156V54M126 34C126 24 144 24 144 34M135 20V25M121 34V28H124V34M146 34V28H149V34M168 54V40H194V54"
          stroke="currentColor"
          strokeWidth="1.15"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path d="M18 58C60 56 110 60 154 57C186 55 212 58 228 57" stroke="currentColor" strokeWidth="0.8" opacity="0.55" />
      </svg>
    )
  }

  return (
    <svg
      viewBox="0 0 960 130"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={`w-full text-[#3F352B] ${className}`}
      aria-hidden="true"
      focusable="false"
    >
      {/* Horizon & Godavari riverbank lines */}
      <line x1="0" y1="106" x2="960" y2="106" stroke="currentColor" strokeWidth="1.25" />
      <path d="M24 114C190 111 320 117 480 114C640 111 790 117 936 114" stroke="currentColor" strokeWidth="0.9" opacity="0.55" />
      <path d="M90 121C240 119 420 123 610 120C740 118 850 122 910 120" stroke="currentColor" strokeWidth="0.7" opacity="0.4" />

      {/* Left: Nanded Fort Gate & Battlements */}
      <g stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M44 106V66H68V52H76V57H84V52H92V57H100V52H108V57H116V52H124V66H150V106" fill="#F2ECE0" fillOpacity="0.45" />
        {/* Archway */}
        <path d="M84 106V80C84 71 108 71 108 80V106" />
        <path d="M89 106V83C89 77 103 77 103 83V106" strokeWidth="0.9" />
        {/* Flagstaff */}
        <line x1="96" y1="52" x2="96" y2="30" />
        <path d="M96 31L111 35L96 39" fill="currentColor" fillOpacity="0.25" />
        {/* Bastion wall right of gate */}
        <path d="M150 74H270V106" />
        <path d="M156 74V68H166V74M176 74V68H186V74M196 74V68H206V74M216 74V68H226V74M236 74V68H246V74M256 74V68H266V74" />
        {/* Trees */}
        <path d="M26 106V92M16 92C10 86 14 75 24 76C27 68 38 70 39 78C46 80 45 92 36 92Z" />
        <path d="M292 106V88M278 88C272 80 278 68 290 70C295 61 310 63 310 74C318 77 316 89 306 88Z" />
      </g>

      {/* Center: Godavari stone bridge */}
      <g stroke="currentColor" strokeWidth="1.05" opacity="0.85">
        <line x1="340" y1="92" x2="610" y2="92" />
        <path d="M356 106V97C356 93 386 93 386 97V106M404 106V97C404 93 434 93 434 97V106M452 106V97C452 93 482 93 482 97V106M500 106V97C500 93 530 93 530 97V106M548 106V97C548 93 578 93 578 97V106" />
      </g>

      {/* Right: Takht Sachkhand Sri Hazur Sahib Gurudwara silhouette */}
      <g stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round">
        <rect x="650" y="70" width="210" height="36" fill="#F2ECE0" fillOpacity="0.45" />
        {/* Side domes / kiosks */}
        <path d="M674 70V54H692V70M674 54C676 45 690 45 692 54" />
        <path d="M818 70V54H836V70M818 54C820 45 834 45 836 54" />
        {/* Central upper pavilion & dome */}
        <rect x="720" y="50" width="70" height="20" />
        <path d="M733 50C733 30 777 30 777 50" fill="#F2ECE0" fillOpacity="0.6" />
        <line x1="755" y1="30" x2="755" y2="18" />
        <circle cx="755" cy="24" r="2" fill="currentColor" />
        {/* Arch bays */}
        <path d="M670 106V84C670 79 684 79 684 84V106M700 106V84C700 79 714 79 714 84V106M734 106V79C734 72 776 72 776 79V106M796 106V84C796 79 810 79 810 84V106M826 106V84C826 79 840 79 840 84V106" />
        {/* Right trees */}
        <path d="M890 106V90M878 90C872 82 879 72 889 73C894 65 906 68 907 77C914 80 912 90 903 90Z" />
      </g>
    </svg>
  )
}
