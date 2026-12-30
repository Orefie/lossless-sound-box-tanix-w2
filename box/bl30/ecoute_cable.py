# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# Modification du BL30 en RAM : écoute de l'interruption 74 (Ethernet) pendant la veille
import struct
OFF=0xf6f81ff0; BASE=0xf7018000
R=lambda f:f+OFF                      # adresse fichier -> RAM
IRQ=74; CAUSE=10
SEND,BT_ON,BT_OFF,REG,UNREG=map(R,(0x9aca2,0x9af54,0x9afb6,0x9fb6a,0x9fc3a))
EN,DIS,CLR=map(R,(0x9fcc4,0x9fd0e,0x9fd54))   # activer, désactiver, effacer l'attente
SITE_ON,SITE_OFF=R(0x9ca6e),R(0x9ca90)   # « j BT_ON » et « jal BT_OFF »
CAVE=0xf7026000
def jal(rd,pc,to):
    o=to-pc; assert -(1<<20)<=o<(1<<20) and o%2==0; o&=0x1fffff
    return ((o>>20)<<31)|(((o>>1)&0x3ff)<<21)|(((o>>11)&1)<<20)|(((o>>12)&0xff)<<12)|(rd<<7)|0x6f
addi=lambda rd,rs,i:((i&0xfff)<<20)|(rs<<15)|(rd<<7)|0x13
sw=lambda rs2,i,rs1:(((i>>5)&0x7f)<<25)|(rs2<<20)|(rs1<<15)|(2<<12)|((i&0x1f)<<7)|0x23
sb=lambda rs2,i,rs1:(((i>>5)&0x7f)<<25)|(rs2<<20)|(rs1<<15)|((i&0x1f)<<7)|0x23
lw=lambda rd,i,rs1:((i&0xfff)<<20)|(rs1<<15)|(2<<12)|(rd<<7)|0x03
RET=0x8067; ra,sp,a0,a1,a2,a4,a5=1,2,10,11,12,14,15
c=[]; pc=lambda:CAVE+4*len(c); lab={}
lab['handler']=pc()
c+=[addi(sp,sp,-32),sw(ra,28,sp),addi(a0,0,IRQ)]; c.append(jal(ra,pc(),DIS))   # niveau haut : couper la ligne avant d'envoyer
c+=[addi(a5,0,CAUSE),sw(a5,0,sp),sw(0,4,sp),sw(0,8,sp),sw(0,12,sp),addi(a0,sp,0)]
c.append(jal(ra,pc(),SEND)); c+=[lw(ra,28,sp),addi(sp,sp,32),RET]
lab['on']=pc()
c+=[addi(sp,sp,-16),sw(ra,12,sp)]; c.append(jal(ra,pc(),BT_ON)); c+=[addi(a0,0,IRQ),addi(a1,0,2)]
h=(lab['handler']+0x800)>>12; c+=[(h<<12)|(a2<<7)|0x37,addi(a2,a2,lab['handler']-(h<<12))]
c.append(jal(ra,pc(),REG))
c.append(addi(a0,0,IRQ)); c.append(jal(ra,pc(),CLR))   # rend a4 = 0xc001000+4*ligne
c+=[addi(a5,0,0xc0),sb(a5,2,a4)]                       # attribut : niveau haut, comme le device tree (SPI 74)
c.append(addi(a0,0,IRQ)); c.append(jal(ra,pc(),EN))
c+=[lw(ra,12,sp),addi(sp,sp,16),RET]
lab['off']=pc()
c+=[addi(sp,sp,-16),sw(ra,12,sp)]; c.append(jal(ra,pc(),BT_OFF))
c.append(addi(a0,0,IRQ)); c.append(jal(ra,pc(),DIS)); c.append(addi(a0,0,IRQ))
c.append(jal(ra,pc(),UNREG)); c+=[lw(ra,12,sp),addi(sp,sp,16),RET]
CODE=struct.pack('<%dI'%len(c),*c)
# (adresse, ancien, nouveau) ; la réserve d'abord, les deux aiguillages ensuite
P=[(CAVE,bytes(len(CODE)),CODE),
   (SITE_OFF,struct.pack('<I',jal(ra,SITE_OFF,BT_OFF)),struct.pack('<I',jal(ra,SITE_OFF,lab['off']))),
   (SITE_ON,struct.pack('<I',jal(0,SITE_ON,BT_ON)),struct.pack('<I',jal(0,SITE_ON,lab['on'])))]
